# How Home motion detects movement with Wi-Fi

This paper explains the detection method, starting with the basics of Wi-Fi. To install or run the
project, see the [README](../README.md).

## Contents

- [Summary](#summary)
- [Background: Wi-Fi and subcarriers](#background-wi-fi-and-subcarriers)
- [1. The physics: many paths, one signal](#1-the-physics-many-paths-one-signal)
- [2. What the board measures: CSI](#2-what-the-board-measures-csi)
- [3. Removing the receiver's own changes](#3-removing-the-receivers-own-changes)
- [4. The motion score](#4-the-motion-score)
- [5. The automatic threshold](#5-the-automatic-threshold)
- [6. The decision](#6-the-decision)
- [7. A real recording](#7-a-real-recording)
- [8. Limits](#8-limits)

## Summary

A Wi-Fi signal bounces around a room before it reaches the receiver. When a person moves,
some of those bounces change, and so does the received signal. Each board measures the signal
about 25 times a second or more. The app scores how much it wobbled over the last 2 seconds
and compares that with the room's normal quiet level. Well above normal means movement.

It answers one question per room: **is something moving here?** It does not measure
position, count people, or recognise who is there.

## Background: Wi-Fi and subcarriers

New to radio? This section explains the ideas the rest of the paper uses.

**Wi-Fi is radio.** Your access point and devices talk by sending radio waves. Like ripples on
water, a wave has a **strength** (how tall the ripple is) and a **phase** (where it is in its
up-and-down cycle). At 2.4 GHz the wave goes up and down 2.4 billion times a second, and each
cycle is about 12 cm long. Radio waves pass through some things, such as thin walls, and bounce
off others, such as metal. People do a bit of everything: they absorb, block and reflect.

**Waves add up.** When two copies of the same wave arrive together, they strengthen each other if they
are in step and weaken each other if they are out of step:

![Two waves in step add up; half a wave apart they nearly cancel](images/waves.svg)

**Data travels in packets.** A device sends short bursts called packets, often lasting well under a
thousandth of a second. Each packet is a fresh chance to measure the room. This project measures
at least 25 a second, a bit like the frames of a video.

**A channel is a slice of frequencies.** Wi-Fi doesn't use one exact frequency. It uses a band of them
called a channel. The boards here use channels 20 MHz wide: channel 5, for example, is centred on
2.432 GHz.

**A channel is split into subcarriers.** Instead of sending one fast stream of data, Wi-Fi sends many
slow ones side by side, each on its own narrow frequency. Think of a motorway with many lanes, or a
piano chord made of many notes. Each lane or note is a **subcarrier**. The technique is called OFDM.

![A 20 MHz channel split into 64 subcarriers, 51 of them used by this project](images/channel.svg)

A 20 MHz channel has 64 subcarriers, 0.3125 MHz apart. In the part of the packet used here, 52 of them
carry a signal. The centre and the edges are left empty. The project skips one more, number 1, because
the ESP32 can corrupt its value. That leaves **51**.

**Every packet starts with a known pattern.** The receiver already knows what this **training field**
should look like. By comparing what arrived with what was sent, it works out what the room did to
each subcarrier: how much weaker it became and how far its phase shifted. Wi-Fi needs this to
decode the data. This project uses it to sense the room.

![A packet starts with training fields, followed by a header and the data](images/packet.svg)

**Why subcarriers help detect movement.** Each has a slightly different wavelength, so the same
reflection can strengthen one and weaken another. If a reflection travels 15 m further than the direct
signal, the two ends of the channel end up a whole cycle apart. With shorter detours the difference is
smaller, but still measurable. Movement therefore changes the *pattern* across the subcarriers, like
hearing a chord change instead of only noticing that the music got louder.

The graph below shows this for a single reflection, such as one from a person. It is calculated with the
formula in section 1. Each line is the pattern the board would see as the reflected path gets longer:

![The pattern across subcarriers changes shape when a path grows by 3 and 6 cm](images/frequency-response.svg)

A real room has many reflections, so real patterns are more complicated, but the effect is the same.

| Term | In short |
|---|---|
| Access point | The box that provides your Wi-Fi: a router or mesh unit |
| Packet | One short burst of data |
| Channel | The slice of frequencies in use |
| Subcarrier | One narrow frequency inside the channel |
| Amplitude | The strength of a wave |
| Phase | Where a wave is in its cycle |
| I and Q | Two numbers that together give a subcarrier's amplitude and phase |
| RSSI | One number for the overall signal strength |
| CSI | The amplitude and phase of every subcarrier, measured from one packet |

## 1. The physics: many paths, one signal

![Wi-Fi reaches the board directly, off a wall, and off a moving person](images/paths.svg)

The signal arrives by several paths at once. The board receives their sum:

$$H(f) = \sum_{n} a_n \, e^{-j 2 \pi f \tau_n}$$

Here $a_n$ is the strength of path $n$ and $\tau_n$ is how long it took to arrive. Paths that
arrive in step strengthen the signal; paths that arrive out of step weaken it.

Walls and furniture give fixed paths, so in a still room $H(f)$ stays nearly constant. A person
is a moving reflector. At 2.4 GHz the wavelength is about 12 cm, so changing a path's length by
only 6 cm can turn strengthening into weakening. Walking therefore makes the signal fluctuate
several times a second.

## 2. What the board measures: CSI

For each packet, the receiver estimates how every subcarrier was changed on the way. This is
**channel state information (CSI)**: a pair of numbers (I and Q) per subcarrier.

CSI is much richer than the usual signal strength reading (RSSI), which is one rough number
for the whole channel. Each subcarrier reacts differently to a moving reflection, so many of
them together reveal small changes that RSSI hides.

The app uses 51 subcarriers from the part of the packet called the legacy training field:

$$A_k = \sqrt{I_k^2 + Q_k^2}$$

## 3. Removing the receiver's own changes

The radio constantly adjusts its own gain, which makes all subcarriers louder or quieter
together. That isn't movement. Dividing each packet by its own average removes it:

$$\hat{A}_k = \frac{A_k}{\frac{1}{51} \sum_{j} A_j}$$

Only the **shape** across subcarriers is left, and that is what movement changes.

![Simulated subcarrier strengths overlap when still and spread apart during movement](images/subcarriers.svg)

## 4. The motion score

Four times a second, the app takes the last 2 seconds of packets. For each subcarrier it
measures the typical distance from that subcarrier's median, then averages the result:

$$\text{score} = \frac{1}{51} \sum_{k} \text{median}_t \left| \hat{A}_k(t) - \text{median}_t \, \hat{A}_k(t) \right|$$

Medians are used instead of averages so that one corrupted packet doesn't look like movement.
With fewer than 12 packets in the window there is no score, and the room shows
"No usable signal".

## 5. The automatic threshold

Every room has its own background level, so a fixed threshold wouldn't suit them all. The app
learns the **quiet level** $q$: the 20th percentile of the scores from the last 30 minutes of signal.

$$\text{threshold} = \max(0.01,\; 1.6 \, q)$$

**Why not the average?** An average rises whenever someone moves, which makes the detector less
sensitive just when a room is in use. On a real recording that started with someone moving, an
average set the threshold at about 0.079 and the quiet level set it at 0.037. The average missed
more than half of the movement the quiet level caught. Neither gave a false alarm in the 11 quiet
minutes that followed.

The quiet level is learned separately for each access point, because a different transmitter
means different paths. A new one takes about a minute. You can also set the threshold by hand.

## 6. The decision

```mermaid
stateDiagram-v2
    direction LR
    Learning --> Still: 60 s of signal
    Still --> Motion: 2 scores in a row above the threshold
    Motion --> Still: 3 s without a trigger
```

Needing two scores in a row filters out single glitches. The 3 seconds stop the result from
flickering. For the dashboard percentage and Google Home, a room also counts as **occupied**
for 30 seconds after movement.

## 7. A real recording

![A real motion score near 0.02 while quiet, rising as high as 0.28 during movement](images/real-recording.svg)

For the first minute the score stays near 0.02. During movement it peaks at 0.28, about seven
times the threshold, which was fixed at 0.038 for this recording.

## 8. Limits

- **Still people are usually missed.** Someone sitting or sleeping moves too little. "No
  movement" does not mean "nobody is there". A mmWave sensor such as the LD2410 suits that better.
- **Anything that moves counts**, including pets, fans and curtains. Microwave ovens can also
  interfere, because they use the same 2.4 GHz band.
- **Rooms can overlap.** A board senses the whole path to its access point, and Wi-Fi passes
  through walls, so movement next door may register.
- **Long, constant movement can become "normal".** Movement for more than 80% of the remembered
  30 minutes raises the quiet level.
- **The evidence is limited.** It has been tried in one home with two boards. Detection worked and
  the rooms were told apart in everyday use, but accuracy hasn't been formally measured.

Don't rely on it for security or safety.
