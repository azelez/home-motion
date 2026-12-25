// Motion sensor node: Wi-Fi, sensing and remote commands. Runs on any board in firmware/boards/.
//
// Joins Wi-Fi, pings the router, and captures Channel State Information (CSI)
// from the replies. Raw CSI goes to the Mac app over UDP; all analysis is there.
// The wire format is documented in app/protocol.py and must match packet_t.

#include <stdatomic.h>
#include <string.h>

#include "board.h"
#include "device.h"
#include "esp_app_desc.h"
#include "esp_attr.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_netif.h"
#include "esp_ota_ops.h"
#include "esp_random.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "lwip/inet.h"
#include "lwip/sockets.h"
#include "light_control.h"
#include "mbedtls/md.h"
#include "mbedtls/sha256.h"
#include "nvs_flash.h"
#include "ping/ping_sock.h"

#include "ota_key.h"             // made by flash.sh
#include "secrets.h"
#include "settings.h"

#define DATA_PORT        5566   // node -> app
#define BEACON_PORT      5567   // app -> node (discovery broadcast)
#define CONTROL_PORT     5568   // app -> node (signed restart and update commands)
#define BEACON_TEXT      "HOME-MOTION-APP"
#define PING_INTERVAL_MS 40     // 25 CSI samples per second
#define CSI_BYTES        128    // LLTF: 64 subcarriers, 2 signed bytes each
#define FLAG_FIRST_WORD_INVALID 0x01

static const char *TAG = "motion";

typedef struct __attribute__((packed)) {
    char     magic[4];      // "HMC1"
    uint8_t  mac[6];        // this board
    uint8_t  bssid[6];      // access point it is joined to
    int8_t   rssi;
    uint8_t  channel;
    uint8_t  flags;
    uint8_t  reserved;
    uint32_t seq;
    uint32_t uptime_ms;
    uint32_t dropped;
    uint16_t csi_len;       // CSI_BYTES, or sizeof(status_t) for a status packet
    int8_t   csi[CSI_BYTES];
} packet_t;

// Sent once a second in place of CSI. Shows where the signal stops if CSI dries up.
typedef struct __attribute__((packed)) {
    uint32_t frames;        // CSI frames from any sender
    uint32_t replies;       // ping replies from the router
    uint8_t  reset_reason;  // esp_reset_reason_t
    uint8_t  restarts;      // self-restarts since CSI last worked
    uint16_t reconnects;    // self-reconnects since boot
} health_t;
_Static_assert(sizeof(health_t) == 12, "wire format changed: update app/protocol.py");

typedef struct __attribute__((packed)) {
    health_t health;
    char     board[24];     // folder name in firmware/boards/, zero padded
    uint8_t  flags;         // DEVICE_* in device.h
    int8_t   celsius;
} status_t;
_Static_assert(sizeof(status_t) == 38, "wire format changed: update app/protocol.py");
_Static_assert(sizeof(BOARD_NAME) <= 24, "board folder name is too long");

// Announcement, so the app finds a board as soon as it is online, before any measurements.
// Broadcast to DATA_PORT three times after getting an IP address, and once when the app asks
// with WHO_TEXT. See docs/protocol.md.
typedef struct __attribute__((packed)) {
    char     magic[4];      // "HMH1"
    uint8_t  version;       // 1
    uint8_t  mac[6];
    uint8_t  flags;         // DEVICE_* in device.h
    char     board[24];     // folder name in firmware/boards/
    char     firmware[32];  // firmware version
    char     name[40];      // name stored on the board, empty if none
    uint32_t uptime_ms;
} hello_t;
_Static_assert(sizeof(hello_t) == 112, "wire format changed: update app/protocol.py");
#define WHO_TEXT "HOME-MOTION-WHO"

#define HEADER_BYTES (sizeof(packet_t) - CSI_BYTES)
_Static_assert(sizeof(packet_t) == 162, "wire format changed: update app/protocol.py");

static QueueHandle_t s_queue;
static uint8_t s_mac[6];
static uint8_t s_bssid[6];
static atomic_uint s_dropped;
static atomic_uint s_server_ip;          // network byte order, 0 = unknown
static atomic_bool s_online;
static esp_ping_handle_t s_ping;
static atomic_uint s_frames;
static atomic_uint s_replies;
static uint16_t s_reconnects;
static atomic_bool s_updating;
static atomic_int s_hellos;            // announcements still to send

// Survive a software restart, so repeated failures can back off.
#define RTC_MAGIC 0x484d4f31
RTC_NOINIT_ATTR static uint32_t s_rtc_magic;
RTC_NOINIT_ATTR static uint32_t s_restarts;

// Runs in the Wi-Fi task: copy and leave, never block.
static void on_csi(void *ctx, wifi_csi_info_t *info)
{
    if (!info || !info->buf || info->len < CSI_BYTES) return;
    atomic_fetch_add(&s_frames, 1);
    // Only unicast replies from our access point to us. Mixing in beacons or
    // other transmitters would look like movement.
    if (memcmp(info->mac, s_bssid, 6) != 0 || memcmp(info->dmac, s_mac, 6) != 0) return;

    packet_t p = {0};
    p.rssi = info->rx_ctrl.rssi;
    p.channel = info->rx_ctrl.channel;
    p.flags = info->first_word_invalid ? FLAG_FIRST_WORD_INVALID : 0;
    p.uptime_ms = (uint32_t)(esp_timer_get_time() / 1000);
    p.csi_len = CSI_BYTES;
    memcpy(p.csi, info->buf, CSI_BYTES);
    if (xQueueSend(s_queue, &p, 0) != pdTRUE) atomic_fetch_add(&s_dropped, 1);
}

static void start_csi(void)
{
    // Legacy training field only, so every sample has the same 64 subcarriers.
    const wifi_csi_config_t cfg = {
        .lltf_en = true,
        .htltf_en = false,
        .stbc_htltf2_en = false,
        .ltf_merge_en = true,
        .channel_filter_en = false,
        .manu_scale = false,
    };
    ESP_ERROR_CHECK(esp_wifi_set_csi_config(&cfg));
    ESP_ERROR_CHECK(esp_wifi_set_csi_rx_cb(on_csi, NULL));
    ESP_ERROR_CHECK(esp_wifi_set_csi(true));
}

static void stop_ping(void)
{
    if (s_ping) {
        esp_ping_stop(s_ping);
        esp_ping_delete_session(s_ping);
        s_ping = NULL;
    }
}

static void on_reply(esp_ping_handle_t handle, void *args)
{
    atomic_fetch_add(&s_replies, 1);
}

static void start_ping(esp_ip4_addr_t gateway)
{
    stop_ping();
    esp_ping_config_t cfg = ESP_PING_DEFAULT_CONFIG();
    cfg.count = ESP_PING_COUNT_INFINITE;
    cfg.interval_ms = PING_INTERVAL_MS;
    cfg.timeout_ms = PING_INTERVAL_MS;   // a lost reply must not stall sampling
    cfg.data_size = 1;
    cfg.task_stack_size = 3072;
    cfg.target_addr.type = IPADDR_TYPE_V4;
    cfg.target_addr.u_addr.ip4.addr = gateway.addr;
    const esp_ping_callbacks_t callbacks = {.on_ping_success = on_reply};
    esp_err_t err = esp_ping_new_session(&cfg, &callbacks, &s_ping);
    if (err == ESP_OK) err = esp_ping_start(s_ping);
    if (err != ESP_OK) ESP_LOGE(TAG, "Could not start ping: %s", esp_err_to_name(err));
}

static void on_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        esp_wifi_connect();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_CONNECTED) {
        const wifi_event_sta_connected_t *e = data;
        memcpy(s_bssid, e->bssid, 6);
        ESP_LOGI(TAG, "Joined access point " MACSTR " on channel %d", MAC2STR(e->bssid), e->channel);
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        const wifi_event_sta_disconnected_t *e = data;
        atomic_store(&s_online, false);
        stop_ping();
        ESP_LOGW(TAG, "Wi-Fi disconnected (reason %d), retrying. "
                      "Reason 201 = network not found on 2.4 GHz; 15, 202 or 204 = usually a wrong password",
                 e->reason);
        esp_wifi_connect();
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        const ip_event_got_ip_t *e = data;
        ESP_LOGI(TAG, "Got IP " IPSTR ", router " IPSTR, IP2STR(&e->ip_info.ip), IP2STR(&e->ip_info.gw));
        atomic_store(&s_online, true);
        atomic_store(&s_hellos, 3);
        start_ping(e->ip_info.gw);
        esp_ota_mark_app_valid_cancel_rollback();   // this firmware can get online, so keep it
    }
}

static void start_wifi(void)
{
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();
    const wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, on_event, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, on_event, NULL));

    wifi_config_t cfg = {
        .sta = {
            .ssid = WIFI_SSID,
            .password = WIFI_PASSWORD,
            // On a mesh, look at every access point and join the strongest.
            .scan_method = WIFI_ALL_CHANNEL_SCAN,
            .sort_method = WIFI_CONNECT_AP_BY_SIGNAL,
        },
    };
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &cfg));
    ESP_ERROR_CHECK(esp_wifi_set_bandwidth(WIFI_IF_STA, WIFI_BW_HT20));
    ESP_ERROR_CHECK(esp_wifi_get_mac(WIFI_IF_STA, s_mac));
    ESP_ERROR_CHECK(esp_wifi_start());
    start_csi();   // fails with ESP_ERR_WIFI_NOT_STARTED if called before esp_wifi_start
    ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_NONE));   // power saving ruins sample timing
}

// Learns the app's address from its broadcast, so the Mac's IP may change.
static void discovery_task(void *arg)
{
    int sock = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    struct sockaddr_in addr = {
        .sin_family = AF_INET,
        .sin_port = htons(BEACON_PORT),
        .sin_addr.s_addr = htonl(INADDR_ANY),
    };
    if (sock < 0 || bind(sock, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        ESP_LOGE(TAG, "Discovery socket failed; set SERVER_IP in secrets.h instead");
        if (sock >= 0) close(sock);
        vTaskDelete(NULL);
        return;
    }
    char buf[32];
    while (true) {
        struct sockaddr_in from;
        socklen_t from_len = sizeof(from);
        int n = recvfrom(sock, buf, sizeof(buf), 0, (struct sockaddr *)&from, &from_len);
        if (n < 0) {
            vTaskDelay(pdMS_TO_TICKS(500));
        } else if (n == strlen(WHO_TEXT) && memcmp(buf, WHO_TEXT, n) == 0) {
            if (atomic_load(&s_hellos) < 1) atomic_store(&s_hellos, 1);
        } else if (strlen(SERVER_IP) == 0 && n == strlen(BEACON_TEXT) && memcmp(buf, BEACON_TEXT, n) == 0 &&
                   atomic_exchange(&s_server_ip, from.sin_addr.s_addr) != from.sin_addr.s_addr) {
            ESP_LOGI(TAG, "Found the app at %s", inet_ntoa(from.sin_addr));
        }
    }
}

static void restart_self(void)
{
    if (s_restarts < 255) s_restarts++;
    device_restart();
}

// Called once a second. Reconnects, then restarts, if CSI stops arriving.
static void check_health(uint32_t csi_count, int64_t uptime_s)
{
    static int bad, good;
    esp_ota_img_states_t state;
    if (atomic_load(&s_updating)) return;
    if (!atomic_load(&s_online)) {
        // A new firmware that can't get online restarts, which brings back the old one.
        if (uptime_s > 90 && esp_ota_get_state_partition(esp_ota_get_running_partition(), &state) == ESP_OK &&
            state == ESP_OTA_IMG_PENDING_VERIFY) device_restart();
        return;   // the Wi-Fi driver is already retrying
    }
    if (csi_count >= 5) {
        bad = 0;
        if (++good >= 60) s_restarts = 0;
        return;
    }
    good = 0;
    bad++;
    // After three failed restarts, only try every 10 minutes.
    int restart_after = s_restarts < 3 ? 45 : 600;
    if (bad == 15) {
        ESP_LOGW(TAG, "No CSI for 15 s (frames %u, ping replies %u). Reconnecting",
                 (unsigned)atomic_load(&s_frames), (unsigned)atomic_load(&s_replies));
        s_reconnects++;
        esp_wifi_set_csi(false);
        esp_wifi_set_csi(true);
        esp_wifi_disconnect();   // on_event reconnects
    } else if (bad >= restart_after && !light_is_on()) {   // never risk the light for sensing
        ESP_LOGW(TAG, "Still no CSI. Restarting");
        restart_self();
    }
}

static bool read_all(int sock, void *buf, size_t len)
{
    for (uint8_t *p = buf; len > 0;) {
        int n = recv(sock, p, len, 0);
        if (n <= 0) return false;
        p += n;
        len -= n;
    }
    return true;
}

typedef struct __attribute__((packed)) {
    uint8_t  command;       // 'R' restart, 'U' update, 'L' light, 'G' get settings, 'S' save settings
    uint32_t size;          // update, save: bytes that follow. Light: 1 = on, 0 = off.
    uint8_t  sha256[32];    // of the bytes that follow
    uint8_t  hmac[32];      // HMAC-SHA256(OTA_KEY, nonce + the fields above)
} control_t;

static bool receive_update(int sock, const control_t *c)
{
    const esp_partition_t *target = esp_ota_get_next_update_partition(NULL);
    esp_ota_handle_t ota;
    if (!target || c->size == 0 || c->size > target->size) return false;
    if (esp_ota_begin(target, OTA_WITH_SEQUENTIAL_WRITES, &ota) != ESP_OK) return false;
    static uint8_t buf[2048];
    uint8_t digest[32];
    mbedtls_sha256_context sha;
    mbedtls_sha256_init(&sha);
    mbedtls_sha256_starts(&sha, 0);
    bool ok = true;
    for (uint32_t left = c->size; ok && left > 0;) {
        size_t n = left < sizeof(buf) ? left : sizeof(buf);
        ok = read_all(sock, buf, n) && esp_ota_write(ota, buf, n) == ESP_OK;
        mbedtls_sha256_update(&sha, buf, n);
        left -= n;
    }
    mbedtls_sha256_finish(&sha, digest);
    mbedtls_sha256_free(&sha);
    if (!ok || memcmp(digest, c->sha256, 32) != 0) {
        esp_ota_abort(ota);
        return false;
    }
    // Another board's firmware could drive the wrong pins, so check who it was built for.
    esp_app_desc_t incoming;
    if (esp_ota_end(ota) != ESP_OK || esp_ota_get_partition_description(target, &incoming) != ESP_OK) return false;
    if (strncmp(incoming.project_name, esp_app_get_description()->project_name, sizeof(incoming.project_name)) != 0) {
        ESP_LOGE(TAG, "Refused firmware for %.32s", incoming.project_name);
        return false;
    }
    return esp_ota_set_boot_partition(target) == ESP_OK;
}

// Each connection gets a fresh nonce, so a recorded command can't be replayed.
static void handle_control(int sock)
{
    uint8_t message[16 + offsetof(control_t, hmac)], expected[32], diff = 0;
    control_t c;
    esp_fill_random(message, 16);
    if (send(sock, message, 16, 0) != 16 || !read_all(sock, &c, sizeof(c))) return;
    memcpy(message + 16, &c, offsetof(control_t, hmac));
    if (mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), (const uint8_t *)OTA_KEY,
                        strlen(OTA_KEY), message, sizeof(message), expected) != 0) return;
    for (int i = 0; i < 32; i++) diff |= expected[i] ^ c.hmac[i];
    if (diff != 0) {
        ESP_LOGW(TAG, "Rejected a command with a bad signature");
        return;
    }
    if (c.command == 'G') {   // reply: "OK", then settings_msg_t
        settings_msg_t m;
        settings_read(&m);
        if (send(sock, "OK", 2, 0) == 2) send(sock, &m, sizeof(m), 0);
        return;
    }
    if (c.command == 'S') {
        settings_msg_t m;
        uint8_t digest[32];
        bool ok = c.size == sizeof(m) && read_all(sock, &m, sizeof(m)) &&
                  mbedtls_sha256((const uint8_t *)&m, sizeof(m), digest, 0) == 0 &&
                  memcmp(digest, c.sha256, 32) == 0 && settings_write(&m);
        send(sock, ok ? "OK" : "NO", 2, 0);
        return;
    }
    if (c.command == 'L') {
        send(sock, c.size <= 1 && light_request(c.size) ? "OK" : "NO", 2, 0);
        return;
    }
    bool ok = c.command == 'R';
    if (c.command == 'U') {
        ESP_LOGI(TAG, "Receiving new firmware");
        atomic_store(&s_updating, true);
        ok = receive_update(sock, &c);
        atomic_store(&s_updating, false);
    }
    send(sock, ok ? "OK" : "NO", 2, 0);
    if (ok) {
        shutdown(sock, SHUT_WR);
        vTaskDelay(pdMS_TO_TICKS(500));
        device_restart();
    }
}

static void control_task(void *arg)
{
    int server = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    struct sockaddr_in addr = {
        .sin_family = AF_INET,
        .sin_port = htons(CONTROL_PORT),
        .sin_addr.s_addr = htonl(INADDR_ANY),
    };
    if (server < 0 || bind(server, (struct sockaddr *)&addr, sizeof(addr)) != 0 || listen(server, 1) != 0) {
        ESP_LOGE(TAG, "Remote control is unavailable");
        vTaskDelete(NULL);
        return;
    }
    while (true) {
        int sock = accept(server, NULL, NULL);
        if (sock < 0) {
            vTaskDelay(pdMS_TO_TICKS(500));
            continue;
        }
        struct timeval timeout = {.tv_sec = 10};
        setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout));
        handle_control(sock);
        close(sock);
    }
}

static void send_hello(int sock, uint32_t server_ip)
{
    hello_t h = {.version = 1, .flags = device_flags(), .uptime_ms = (uint32_t)(esp_timer_get_time() / 1000)};
    memcpy(h.magic, "HMH1", 4);
    memcpy(h.mac, s_mac, 6);
    strlcpy(h.board, board_name(), sizeof(h.board));
    strlcpy(h.firmware, esp_app_get_description()->version, sizeof(h.firmware));
    settings_name(h.name);
    struct sockaddr_in to = {
        .sin_family = AF_INET,
        .sin_port = htons(DATA_PORT),
        .sin_addr.s_addr = htonl(INADDR_BROADCAST),
    };
    sendto(sock, &h, sizeof(h), 0, (struct sockaddr *)&to, sizeof(to));
    if (server_ip) {
        to.sin_addr.s_addr = server_ip;
        sendto(sock, &h, sizeof(h), 0, (struct sockaddr *)&to, sizeof(to));
    }
}

static void sender_task(void *arg)
{
    int sock = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    ESP_ERROR_CHECK(sock < 0 ? ESP_FAIL : ESP_OK);
    int yes = 1;
    setsockopt(sock, SOL_SOCKET, SO_BROADCAST, &yes, sizeof(yes));
    uint32_t seq = 0, csi_count = 0;
    int64_t next_status = 0;
    packet_t p;

    while (true) {
        bool have_csi = xQueueReceive(s_queue, &p, pdMS_TO_TICKS(200)) == pdTRUE;
        int64_t now = esp_timer_get_time();
        bool status_due = now >= next_status;
        uint32_t ip = atomic_load(&s_server_ip);
        bool can_send = ip != 0 && atomic_load(&s_online);

        for (int kind = 0; kind < 2; kind++) {
            if (kind == 0 ? !have_csi : !status_due) continue;
            if (kind == 1) {
                // Once a second, so the app can tell "no CSI" from "board is off".
                memset(&p, 0, sizeof(p));
                p.uptime_ms = (uint32_t)(now / 1000);
                status_t h = {
                    .health = {
                        .frames = atomic_load(&s_frames),
                        .replies = atomic_load(&s_replies),
                        .reset_reason = esp_reset_reason(),
                        .restarts = s_restarts,
                        .reconnects = s_reconnects,
                    },
                    .flags = device_flags(),
                    .celsius = device_celsius(),
                };
                strlcpy(h.board, board_name(), sizeof(h.board));
                memcpy(p.csi, &h, sizeof(h));
                p.csi_len = sizeof(h);
                check_health(csi_count, now / 1000000);
                if (atomic_load(&s_online) && atomic_load(&s_hellos) > 0) {
                    atomic_fetch_sub(&s_hellos, 1);
                    send_hello(sock, ip);
                }
                next_status = now + 1000000;
                ESP_LOGI(TAG, "%lu CSI samples/s, app %s", (unsigned long)csi_count,
                         ip ? "found" : "not found yet (is it running on this network?)");
                csi_count = 0;
            } else {
                csi_count++;
            }
            if (!can_send) continue;
            memcpy(p.magic, "HMC1", 4);
            memcpy(p.mac, s_mac, 6);
            memcpy(p.bssid, s_bssid, 6);
            p.seq = seq++;
            p.dropped = atomic_load(&s_dropped);
            struct sockaddr_in to = {
                .sin_family = AF_INET,
                .sin_port = htons(DATA_PORT),
                .sin_addr.s_addr = ip,
            };
            if (sendto(sock, &p, HEADER_BYTES + p.csi_len, 0, (struct sockaddr *)&to, sizeof(to)) < 0) {
                atomic_fetch_add(&s_dropped, 1);
            }
        }
    }
}

void app_main(void)
{
    if (!device_start()) return;   // safe mode: the light works, nothing else runs

    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);
    settings_start();

    if (s_rtc_magic != RTC_MAGIC) {   // power was off
        s_rtc_magic = RTC_MAGIC;
        s_restarts = 0;
    }

    s_queue = xQueueCreate(32, sizeof(packet_t));
    ESP_ERROR_CHECK(s_queue ? ESP_OK : ESP_ERR_NO_MEM);
    start_wifi();
    clock_start();

    if (strlen(SERVER_IP) > 0) {
        atomic_store(&s_server_ip, inet_addr(SERVER_IP));
    }
    xTaskCreate(discovery_task, "discovery", 4096, NULL, 4, NULL);   // also answers WHO_TEXT
    xTaskCreate(sender_task, "sender", 4096, NULL, 5, NULL);
    xTaskCreate(control_task, "control", 6144, NULL, 3, NULL);
}
