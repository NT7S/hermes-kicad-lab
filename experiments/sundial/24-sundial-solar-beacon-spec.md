# Engineering Specification: **Sundial** — Clockless Solar Supercapacitor OHFD Beacon

> **Document Purpose:** Self-contained hardware, firmware, and mechanical engineering specification intended for handoff to a local design/coding agent to produce KiCad schematics & PCB, JLCPCB PCBA fabrication outputs, a 1-click DigiKey builder cart, parametric 3D-printable PETG enclosure files, and Arduino (`megaTinyCore`) firmware.
>
> **Project Lineage:** Etherkit / NT7S open-source hardware (CERN-OHL-S v2 for hardware & CAD; MIT for firmware).
> **Target Protocol & Libraries:** `open-hf-2800` **OHFD30 / OHFD60 / OHFD120** asynchronous deep-SNR 8-FSK beacon & telemetry modes using **Etherkit `JTEncode` v1.6.0+** and **Etherkit `Si5351Arduino` v2.x**.

---

## 1. Concept, Name & Design Philosophy

### Name: **Sundial**
*"Why is a clockless HF beacon called **Sundial**? Because the sun is the only clock it needs."*

OHFD's asynchronous Costas synchronization (`±110 Hz` capture, `±4.0 Hz/min` drift tolerance) eliminates the GPS receiver, RTC coin cell, and NTP network dependency that complicate WSPR beacons. **Sundial** showcases that advantage in hardware: a pocket-sized, weather-resistant, solar-powered 10 mW HF telemetry beacon that wakes from a dead supercapacitor at dawn, measures its own supercap voltage (and optional outdoor temperature/pressure/humidity via a Qwiic BME280), and transmits a single OHFD frame that lands directly on **PSKReporter** and **`aprs.fi`**.

*(Note: All silkscreen and enclosure text should be parameterized so the board name can be changed cleanly before fabrication.)*

### Core Design Goals
1. **Free-Giveaway-Friendly Split Assembly:**
   - **JLCPCB Economic PCBA (top-side SMD only):** Populates the fine-pitch core — `ATtiny3226`, `Si5351A-B-GT`, `25 MHz TCXO` (same part family used on `etherkit/Si5351BCBreakout`), power management, and passives. Keeps extended-library part count to **3–4 parts** so batch unit cost stays ~$5–$6 @ qty 30.
   - **Builder Through-Hole Kit (1-click DigiKey cart + toroids):** Builder solders only easy through-hole parts — low-ESR supercapacitor, 5th-order Chebyshev LPF (2 toroids + 3 radial C0G caps), edge-launch SMA, solar panel leads, and optional Qwiic BME280.
   - **Pre-Flashed Zero-IDE Setup:** Jason pre-flashes boards via a 3-pin UPDI pogo jig before mailing; recipients configure their callsign, grid, band, and tier over a 3.3 V UART console stored in internal EEPROM (no Arduino IDE required).
2. **True Dawn Cold-Start & Sub-5 µA Sleep:**
   - Must cold-start cleanly from `0.0 V` under weak overcast dawn light (`< 1 mA` panel current) without brown-out latchup.
   - Deep-sleep quiescent draw `< 6 µA` total (target `~4 µA`) so even indoor windowsill light charges the supercapacitor.
3. **Rock-Solid RF & Symbol Timing:**
   - Regulated `3.30 V` RF rail during TX (zero voltage-sag frequency pushing during 110 s OHFD120 bursts).
   - `±500 ppb` 25 MHz TCXO reference + clever single-wire pre-TX RC oscillator calibration from `Si5351A CLK1` so OHFD120 symbol timing stays within `< 0.03` symbols across `-30 °C` to `+85 °C` with **zero active secondary clocks during TX**.
   - FCC Part 97.307(d) compliant harmonic suppression (`≥ 45 dBc` at 2nd/3rd harmonics).
   - Optional 0805 Pi-attenuator pads (default `0 Ω` through) for **Sub-Milliwatt Club** operation down to `-30 dBm` (`1 µW`).
4. **Self-Contained 3D-Printable PETG Package:**
   - PCB outline, mounting holes, and connector coordinates engineered hand-in-hand with a parametric, support-free **PETG** enclosure (targeted at an Elegoo Centauri Carbon 2 / standard FDM printer) that integrates the solar panel into the lid, protects the PCB from weather, and optionally vents an internal BME280.

---

## 2. System Architecture

```mermaid
flowchart LR
    SOL["5.5V Solar Panel<br/>(70x55 or 66x66 mm)"] --> ZN["D2: MM1W5V1<br/>5.1V 1W Shunt Clamp"]
    ZN --> OR["D1: BAT54C<br/>Dual Schottky OR"]
    AUX["AUX 5V / Bench<br/>+ 22Ω Inrush Limiter"] --> OR
    OR --> CAP["C_SUPER: 5.5V 5.0F<br/>(or 2.5F) Low-ESR<br/>Supercapacitor"]
    CAP --> DIV["2.2M / 1.0M Divider<br/>+ 100nF (1.56 uA)"]
    DIV --> ADC["ATtiny3226 PA4<br/>(12-bit ADC, 2.048V VREF)"]
    CAP --> LDO["U1: XC6206P332MR-G<br/>3.3V LDO (Iq = 1 uA)"]
    LDO --> MCU["U2: ATtiny3226-XF<br/>3.3V_MCU Always-On<br/>(PIT Sleep ~1 uA)"]
    LDO --> SW["Q1: AO3401A<br/>High-Side Soft-Start<br/>Switch (PA5 active-low)"]
    SW --> VSW["3.3V_SW Rail<br/>(0 uA in Sleep)"]
    VSW --> TCXO["U3: 25 MHz TCXO<br/>C48888230 (±500 ppb)"]
    VSW --> SI["U4: Si5351A-B-GT<br/>MSOP-10 Synth"]
    VSW --> QWIIC["J3: Qwiic I2C<br/>Optional BME280/BMP280"]
    TCXO -- "10 nF AC-couple" --> SI
    SI -- "CLK1 -> 1kΩ -> PA3<br/>(50 ms pre-TX cal only)" --> MCU
    SI -- "CLK0 (+10 dBm)" --> ATT["Optional 0805<br/>Pi-Attenuator (0Ω std)"]
    ATT --> LPF["5th-Order Chebyshev LPF<br/>(2x T37 Toroid + 3x C0G)"]
    LPF --> SMA["J1: Edge-Launch SMA<br/>50Ω Antenna"]
```

---

## 3. Electrical Design Specification

### 3.1 Power Supply, Supercapacitor & Cold-Start Architecture

#### Solar Input & Overvoltage Protection
- **Solar Panel Input (`J2`):** 2-pin 2.54 mm pitch through-hole header (dual-footprint compatible with 2.0 mm JST-PH or direct soldered leads). Target panel: `5.5 V–6.0 V` nominal (`Vmp ≈ 5.5 V`, `Voc ≤ 8.5 V`, `Isc ≤ 120 mA`).
- **Shunt Overvoltage Clamp (`D2` — `MM1W5V1`, LCSC `C22395526`, 5.1 V, 1 W, SOD-123, Preferred):**
  - **CRITICAL PLACEMENT:** Connect `D2` cathode to `SOLAR+` and anode to `GND` **upstream (panel side) of blocking diode `D1`**.
  - **Why:** A 5.1 V Zener has a soft knee (`4.84–5.36 V` @ `Izt`) that would leak 50–300 µA if placed directly across the supercapacitor. Placed upstream of `D1`:
    1. In bright sun, `D2` clamps `SOLAR+` to `≤ 5.36 V`; after `D1`'s forward drop (`~0.15–0.30 V`), `V_CAP` tops out at **`4.85–5.21 V`**, strictly below both the `5.4 V / 5.5 V` supercapacitor max and the `6.0 V` `XC6206` max.
    2. At night or in dim light, `D1` reverse-blocks `D2` completely, contributing **0.0 µA** discharge from the supercapacitor.
    3. At `Isc = 120 mA`, max dissipation in `D2` is `5.2 V × 0.12 A = 0.62 W`, comfortably within the `1.0 W` SOD-123 rating (give `D2` generous copper pours on both pads for heatsinking).
- **Reverse-Blocking & Dual-Source OR Diode (`D1` — `BAT54C`, LCSC `C22466350` or Nexperia `C37704`, SOT-23, dual common-cathode Schottky, 200 mA, `Ir ≤ 2 µA`, Preferred):**
  - Anode 1 (`Pin 1`): `SOLAR+` (after `D2`).
  - Anode 2 (`Pin 2`): `AUX_5V` via **`R_LIM` (`22 Ω` 0805)** inrush limiter (protects `BAT54C` if a stiff 5 V USB/bench supply is plugged into a `0 V` supercapacitor: `5 V / 22 Ω = 227 mA` peak, decaying rapidly; supports `40 mA` TX with only `0.88 V` drop → `4.1 V` at LDO input).
  - Cathode (`Pin 3`): `V_CAP` rail.
- **Auxiliary / Bench Power Header (`J4`):** 2-pin 2.54 mm header (`AUX_5V`, `GND`) plus a 2-pin jumper (`JP_CAP`) optionally isolating the supercapacitor on the bench for instant power-off testing.

#### Supercapacitor Selection & Energy Budget
- **CRITICAL WARNING — Low ESR Required:** Do **NOT** specify coin-cell RTC backup supercapacitors (e.g., Eaton `KR-5R5C155-R`, ESR ~30 Ω). Under a `40 mA` TX load, a `30 Ω` ESR drops `1.2 V` immediately upon key-down!
- **Required Supercapacitor (`C_SUPER`):** Radial/horizontal **low-ESR (`< 0.25 Ω`)** dual-cell `5.4–5.5 V` supercapacitor:
  - **Recommended Primary (5.0 F, horizontal low-profile):** Eaton `PHV-5R4H505-R` (`5.0 F`, `5.4 V`, ESR `~65–70 mΩ`, horizontal mount — ideal for sleek PETG enclosure) or Cornell Dubilier `DGH505Q5R5` (`5.0 F`, `5.5 V`, ESR `~80 mΩ`, vertical radial) or KYOCERA AVX `SCMT22F505PRBA0` (`5.0 F`, `5.5 V`).
  - **Compact Alternate (2.5 F):** Cornell Dubilier `DGH255Q5R5` (`2.5 F`, `5.5 V`, ESR `~140 mΩ`).
  - **PCB Footprint:** Provide dual-pitched through-hole supercapacitor pads (e.g., `5.0 mm` and `10.0 mm` / `15.5 mm` pitch options with clear silkscreen polarity `+` / `-` and body outline keepout) so builders can fit either horizontal (`PHV-5R4H505-R`) or vertical (`DGH505Q5R5` / `DGH255Q5R5`) supercapacitors without respins.

| Operating State | Supply Current (3.3 V / V_CAP) | Duration / Duty | Charge per Event ($Q$) | $\Delta V$ on 5.0 F | $\Delta V$ on 2.5 F |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Deep Sleep (`PWR_DOWN` + PIT)** | **`~4.1 µA`** total (`1.0 µA` MCU + `1.0 µA` LDO + `1.56 µA` divider + `<0.5 µA` D1) | Continuous between TX | `0.25 mC / min` | `0.05 mV / min` | `0.10 mV / min` |
| **Wake + ADC Check (sub-threshold)** | `~0.8 mA` (@ 2.5 MHz) | `2 ms` every `32 s` | `1.6 µC` (`0.05 µA` avg) | negligible | negligible |
| **Pre-TX (BME280 + 50 ms TCXO cal)** | `~20 mA` | `80 ms` | `1.6 mC` | `0.3 mV` | `0.6 mV` |
| **OHFD30 TX (`8 mA` Si5351 drive)** | `~40 mA` | `27.52 s` | **`1.10 C`** | **`0.22 V`** | **`0.44 V`** |
| **OHFD60 TX (`8 mA` Si5351 drive)** | `~40 mA` | `55.04 s` | **`2.20 C`** | **`0.44 V`** | **`0.88 V`** |
| **OHFD120 TX (`8 mA` Si5351 drive)** | `~40 mA` | `110.08 s` | **`4.40 C`** | **`0.88 V`** | `1.76 V` *(needs sun)* |

*Usable supercap window (`4.85 V` charged → `3.50 V` LDO dropout margin): `ΔV_avail = 1.35 V` → `6.75 C` on `5.0 F` (enough for **6× OHFD30**, **3× OHFD60**, or **1.5× OHFD120** in complete darkness!).*

#### 3.3 V Regulation & Switched RF/Sensor Rail
- **Always-On 3.3 V LDO (`U1` — `XC6206P332MR-G`, Torex Semicon, LCSC `C5446`, SOT-23-3L, JLCPCB Basic):**
  - `Vin max = 6.0 V`, `Vout = 3.3 V`, `Iout max = 200 mA`, `Iq = 1.0 µA`, dropout `~160–200 mV` @ `40 mA`.
  - Pinout (verified): `1 = GND`, `2 = Vout`, `3 = Vin`.
  - Decoupling: `4.7 µF` 0805 (`C1779`) + `100 nF` 0603 (`C14663`) on `Vin`; `10 µF` 0805 (`C15850`) + `100 nF` 0603 (`C14663`) on `Vout` (`3.3V_MCU`).
- **High-Side Power Switch (`Q1` — `AO3401A`, LCSC `C15127`, SOT-23, P-MOSFET, `RDS(on) ≤ 85 mΩ @ 2.5 V`, JLCPCB Basic):**
  - Pinout (verified): `1 = Gate`, `2 = Source (3.3V_MCU)`, `3 = Drain (3.3V_SW)`.
  - **Soft-Start Gate Network:** `100 kΩ` pull-up (`R_G_PU`) from Gate to `3.3V_MCU` (keeps `3.3V_SW` strictly OFF during reset/UPDI/cold-boot), `10 kΩ` series resistor (`R_G_SER`) from `ATtiny3226 PA5` (`RF_PWR_EN_N`) to Gate, and `100 nF` (`C_G_SS`) from Gate to Source (`3.3V_MCU`). This limits turn-on slew (`τ ≈ 1 ms`) so charging the Si5351A/TCXO/BME280 decoupling caps never sags `3.3V_MCU` into BOD!
  - **`3.3V_SW` powers:** `Si5351A` (`VDD` & `VDDO`), `25 MHz TCXO` (`VDD`), `Qwiic` connector `3.3V`, and both `4.7 kΩ` I2C pull-up resistors (`R1`, `R2`).
  - **Zero Back-Powering Rule:** Because I2C pull-ups are on `3.3V_SW`, firmware **must** disable `TWI0` and drive `PB0 (SCL)`, `PB1 (SDA)`, and `PA3 (CLK1_CAL)` LOW (or `INPUT_DISABLE`) *before* deasserting `PA5` (`HIGH`) to turn off `Q1`.

#### Supercapacitor Voltage Sensing (`VCAP_ADC`)
- Resistor divider directly from `V_CAP` to `GND`: **`R_DIV_TOP = 2.2 MΩ` (`C22938`, Preferred)** and **`R_DIV_BOT = 1.0 MΩ` (`C22935`, Basic)**, midpoint bypassed to `GND` with **`C_DIV = 100 nF` (`C14663`, Basic)** and routed to `ATtiny3226 PA4` (`AIN4`).
- **Math:**
  - Divider ratio: $k = \frac{1.0}{2.2 + 1.0} = 0.3125$.
  - At `V_CAP = 5.5 V`: `V_ADC = 1.719 V` (safely below both `2.048 V` internal `VREF` and `3.3 V` MCU `VDD` — zero ESD diode conduction even if MCU is at `2.6 V`!).
  - Continuous current at `5.0 V`: `5.0 V / 3.2 MΩ = 1.56 µA`.
  - Firmware selects `ATtiny3226` internal **`2.048 V` `VREF`** (12-bit ADC: `1 LSB = 0.500 mV` at pin = **`1.600 mV`** at `V_CAP`), sets extended sample length (`ADC0.SAMPCTRL = 16`), and averages 4 readings.

---

### 3.2 Microcontroller (`ATtiny3226-XF`, SSOP-20)

- **Part:** Microchip `ATTINY3226-XF` (`SSOP-20`, LCSC `C3235640`, Extended, `32 KB` Flash, `3 KB` SRAM, `256 B` EEPROM, `1.8–5.5 V`, 12-bit differential ADC, internal `OSCULP32K` + PIT).
  - *Drop-in alternative if SSOP-20 stock dips:* `ATTINY3226-SU` (`SOIC-20`, `C3234898`) or `ATTINY3226-MF` (`VQFN-20`, `C3216895`) — **SSOP-20 (`C3235640`) is preferred** for highest JLCPCB stock (109+) and easy visual inspection/rework.
- **Decoupling:** `100 nF` (`C14663`) placed within 2 mm of Pin 1 (`VDD`) and Pin 20 (`GND`).

#### Verified 20-Pin Assignment (`ATTINY3226-XF` SSOP-20)

| Pin | Port | Net Name | Direction / Type | Function |
| :-: | :--- | :--- | :--- | :--- |
| 1 | `VDD` | `3.3V_MCU` | Power | Always-on 3.3 V rail |
| 2 | `PA4` | `VCAP_ADC` | Analog In (`AIN4`) | Supercapacitor voltage divider (`1.0M / 3.2M`) |
| 3 | `PA5` | `RF_PWR_EN_N` | Digital Out (OD/PP) | Active-LOW gate drive for `Q1` (`AO3401A`) via `10 kΩ` |
| 4 | `PA6` | `TX_LED` | Digital Out | Status/TX LED via `1 kΩ` to GND (`C2286` Red or `C2297` Green) |
| 5 | `PA7` | `MODE_BTN_N` | Digital In (PU on wake) | Tactile button / test pad to GND (hold at boot = force CLI; short press = manual TX) |
| 6 | `PB5` | `PTT_OUT` | Digital Out | Optional external PA / T-R switch PTT (active-HIGH, broken out to test pad) |
| 7 | `PB4` | `AUX_ADC` | Analog In | Optional external thermistor / solar-sense test pad |
| 8 | `PB3` | `UART_RX` | `USART0 RXD` | 3.3 V serial config console RX (`J6` pin 2) |
| 9 | `PB2` | `UART_TX` | `USART0 TXD` | 3.3 V serial config console TX (`J6` pin 1) |
| 10 | `PB1` | `I2C_SDA` | `TWI0 SDA` | I2C data to `Si5351A` + `Qwiic` (`4.7 kΩ` pull-up to `3.3V_SW`) |
| 11 | `PB0` | `I2C_SCL` | `TWI0 SCL` | I2C clock to `Si5351A` + `Qwiic` (`4.7 kΩ` pull-up to `3.3V_SW`) |
| 12 | `PC0` | `CFG0` | Digital In | Optional solder-jumper / test pad (band or mode strap) |
| 13 | `PC1` | `CFG1` | Digital In | Optional solder-jumper / test pad |
| 14 | `PC2` | `CFG2` | Digital In | Optional solder-jumper / test pad |
| 15 | `PC3` | `SPARE_IO` | Digital I/O | Spare GPIO / debug test pad |
| 16 | `PA0` | `UPDI` | `UPDI` | Single-wire programming pin (`J5` pin 1; `4.7 kΩ` optional series or direct, no cap!) |
| 17 | `PA1` | `SPARE_PA1` | NC / Test Pad | Unused (configure `INPUT_DISABLE` in sleep) |
| 18 | `PA2` | `SPARE_PA2` | NC / Test Pad | Unused (configure `INPUT_DISABLE` in sleep) |
| 19 | `PA3` | `CLK1_CAL` | Digital In (`EXTCLK`/EVSYS) | `Si5351A CLK1` via `1 kΩ` series resistor (50 ms pre-TX RC osc calibration) |
| 20 | `GND` | `GND` | Power | Ground plane |

> **CRITICAL UPDI RULE:** Keep Pin 16 (`PA0 / UPDI`) completely free of capacitors and pull-downs. Route cleanly to the 3-pin UPDI header (`J5`: `1=UPDI, 2=GND, 3=3.3V_MCU`).

---

### 3.3 25 MHz TCXO & Si5351A RF Synthesizer

#### 25 MHz TCXO (`U3` — `Si5351BCBreakout` Heritage)
- **Primary Part (exact `etherkit/Si5351BCBreakout` TCXO):**
  - **LCSC:** **`C48888230`**
  - **MPN:** `OW2EL89CENUXK7YLC-25M` (YXC Crystal Oscillators)
  - **Package:** `SMD3225-4P` (`3.2 × 2.5 mm`, 4-pad)
  - **Specs:** `25.000 MHz`, `3.3 V`, **Clipped Sine Wave**, **`±500 ppb` (`±0.5 ppm`)**, `-30 °C to +85 °C`, `~$0.58–$0.81`.
  - **Pinout (verified via LCSC):** `Pin 1 = NC`, `Pin 2 = GND`, `Pin 3 = OUTPUT`, `Pin 4 = VDD`.
- **Pin-for-Pin In-Stock JLCPCB Drop-In Alternates** *(note: `C48888230` showed 0 live JLCPCB stock on 2026-12-23 UTC; specify the exact `SMD3225-4P` footprint so assembly can use `C48888230` when restocked or drop in either alternate with zero PCB changes)*:
  1. **`C47018481`** (`3T025000VX`, SMD3225-4P, `25 MHz`, `1.8–3.3 V`, **Clipped Sine**, **`±500 ppb`**, `1.5 mA`, `-40 to +85 °C`, 2,360 in stock, `$0.82`). Pinout: `1=NC/GND, 2=GND, 3=OUTPUT, 4=VDD` *(leave Pin 1 NC on PCB so both `NC` and `NC/GND` parts work cleanly)*.
  2. **`C56451597`** (`OW2EL89CEIUKWYYLC-25M`, YXC same series, SMD3225-4P, `25 MHz`, `3.3 V`, Clipped Sine, `±2.5 ppm`, 983 in stock, `$0.63`).
- **TCXO-to-Si5351A Coupling:**
  - Connect `U3 Pin 3 (OUTPUT)` through **`C_TCXO = 10 nF` 0603 (`C57112`, Basic)** directly to **`U4 Pin 2 (XA)`**.
  - Leave **`U4 Pin 3 (XB)` unconnected (NC)**.
  - Place `100 nF` (`C14663`) + `4.7 µF` (`C1779`) directly adjacent to `U3 Pin 4 (VDD)` on `3.3V_SW`.
  - Keep trace between `U3 Pin 3` → `C_TCXO` → `U4 Pin 2` `< 6 mm` long over solid ground plane.

#### Si5351A Clock Generator (`U4`)
- **Part:** Skyworks / Silicon Labs **`SI5351A-B-GTR`** (`MSOP-10`, LCSC **`C504891`**, Extended, 21,708 in stock, `$1.19`).
- **Pinout (verified via LCSC):**
  - `1 = VDD` (`3.3V_SW` + `100 nF` + `4.7 µF`)
  - `2 = XA` (from `C_TCXO` `10 nF`)
  - `3 = XB` (NC)
  - `4 = SCL` (`I2C_SCL`, `4.7 kΩ` pull-up to `3.3V_SW`)
  - `5 = SDA` (`I2C_SDA`, `4.7 kΩ` pull-up to `3.3V_SW`)
  - `6 = CLK2` (NC)
  - `7 = VDDO` (`3.3V_SW` + `100 nF`)
  - `8 = GND` (solid GND via)
  - `9 = CLK1` → **`R_CAL = 1 kΩ` 0603 (`C21190`, Basic)** → `ATtiny3226 PA3 (CLK1_CAL)`
  - `10 = CLK0` → **`C_RF_DC = 100 nF` 0603 (`C14663`, Basic)** → Pi-Attenuator → 5th-Order Chebyshev LPF → SMA `J1`.

#### Why `CLK1 → PA3` Is Mandatory (Preventing OHFD120 Symbol-Rate Drift)
The ATtiny3226 internal RC oscillator drifts up to `±2%–4%` over temperature. Across a 172-symbol **OHFD120** frame (`110.08 s`), a `2%` MCU clock error shifts the final Costas array by **3.44 symbols**, causing decode failure.
- **Zero-Spur Solution (using `Etherkit Si5351Arduino`):** Right after `3.3V_SW` powers on (before keying `CLK0`), firmware initializes `si5351.init(SI5351_CRYSTAL_LOAD_8PF, 25000000UL, tcxo_corr_ppb)` *(note: per `si5351.h`, `SI5351_CRYSTAL_LOAD_0PF` is not a legal load register value — use `_6PF` or `_8PF`, which is benign behind the `10 nF` AC-coupling cap)*, routes `CLK1` to **PLLA = `700.000000 MHz`** (`si5351.set_ms_source(SI5351_CLK1, SI5351_PLLA)`), and enables a `2 mA` reference clock on `CLK1` — either **`1.000000 MHz`** via `si5351.set_freq_manual(100000000ULL, 70000000000ULL, SI5351_CLK1)` (`MS1 = 700` exact integer, PLLB stays off!) or **`15,625.00 Hz`** via `si5351.set_freq(1562500ULL, SI5351_CLK1)`.
- Firmware counts an exact `50.000 ms` TCXO reference window on `ATtiny3226 PA3` (`50,000` ticks @ `1 MHz` via EVSYS → `TCA0`, or `781` ticks @ `15.625 kHz`) against the internal oscillator → computes exact temperature-compensated `ticks_per_symbol` to **`< ±200 ppm` (`< 0.03` symbols drift over 110 s)**!
- Firmware then **disables and powers down `CLK1`** (`si5351.output_enable(SI5351_CLK1, 0); si5351.set_clock_pwr(SI5351_CLK1, 0);`) completely before enabling `CLK0` on air, guaranteeing **zero `CLK1` switching spurs** in the transmitted RF spectrum.

---

### 3.4 RF Output Stage, Sub-Milliwatt Pi-Attenuator & Multi-Band LPF

#### Optional Sub-Milliwatt Club Pi-Attenuator (0805 SMD Pads)
Between `C_RF_DC` (`100 nF`) and LPF input, place a 3-resistor 0805 Pi-pad (`R_ATT1` shunt, `R_ATT2` series, `R_ATT3` shunt):
- **Factory PCBA Default (0 dB / ~+10 dBm = 10 mW):** `R_ATT2 = 0 Ω` 0805 (`C17477`, Basic); `R_ATT1` & `R_ATT3` = DNP.
- **Builder Sub-Milliwatt Mod Values (50 Ω matched):**

| Attenuation | Approx. Output (`8 mA` / `2 mA` drive) | `R_ATT1` & `R_ATT3` (Shunt) | `R_ATT2` (Series) |
| :--- | :--- | :--- | :--- |
| `0 dB` *(default)* | `+10 dBm` (`10 mW`) / `+3 dBm` (`2 mW`) | DNP | `0 Ω` |
| `10 dB` | `0 dBm` (`1 mW`) / `-7 dBm` (`200 µW`) | `100 Ω` (`96 Ω` exact) | `68 Ω` (`71 Ω` exact) |
| `20 dB` | `-10 dBm` (`100 µW`) / `-17 dBm` (`20 µW`) | `62 Ω` (`61 Ω` exact) | `240 Ω` (`247 Ω` exact) |
| `30 dB` | `-20 dBm` (`10 µW`) / `-27 dBm` (`2 µW`) | `51 Ω` (`53 Ω` exact) | `750 Ω` (`789 Ω` exact) |

#### On-Board 5th-Order Chebyshev Low-Pass Filter (0.1 dB Ripple, 50 Ω, Shunt-First Pi)
Topology: **`C_LPF1 (shunt) — L_LPF1 (series) — C_LPF2 (shunt) — L_LPF2 (series) — C_LPF3 (shunt)`** → `J1` (Edge-launch SMA).
- **Footprints:**
  - `C_LPF1`, `C_LPF2`, `C_LPF3`: Through-hole radial ceramic C0G/NP0, `5.08 mm` (`0.200"`) lead spacing (`50 V` min).
  - `L_LPF1`, `L_LPF2`: Through-hole powdered-iron toroids (`T37-6` or `T37-2`, `9.5 mm` OD × `3.3 mm` thick), mounted vertically at **90° orthogonal angles** (`L_LPF1` parallel to X, `L_LPF2` parallel to Y) with `≥ 4 mm` spacing to minimize mutual coupling and preserve stopband depth.
- **Verified Multi-Band Winding & Component Table** *(calculated via QRPedia `design_lc_filter` + `toroid_turns`, #26 AWG enameled magnet wire, E12 standard C0G capacitors)*:

| Band | OHFD Calling Dial (USB) | OHFD Center RF | Filter $f_c$ | `C_LPF1` & `C_LPF3` (C0G) | `C_LPF2` (C0G) | `L_LPF1` & `L_LPF2` Target | Toroid Core | Turns (#26 AWG) | Cut Wire Length |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **40 m** | `7.0440 MHz` | `7.0466 MHz` | `8.0 MHz` | `470 pF` | `820 pF` | `1.36 µH` | `T37-2` (red) | **18 T** (`1.30 µH`) | `30 cm` (`12"`) |
| **30 m** | `10.1450 MHz` | `10.1476 MHz` | `11.5 MHz` | `330 pF` | `560 pF` | `0.95 µH` | `T37-6` (yellow) | **18 T** (`0.97 µH`) | `30 cm` (`12"`) |
| **20 m *(default)*** | **`14.0850 MHz`** | **`14.0876 MHz`** | **`16.0 MHz`** | **`220 pF`** | **`390 pF`** | **`0.68 µH`** | **`T37-6` (yellow)** | **15 T** (`0.68 µH`) | `26 cm` (`10"`) |
| **15 m** | `21.0850 MHz` | `21.0876 MHz` | `23.5 MHz` | `150 pF` | `270 pF` | `0.46 µH` | `T37-6` (yellow) | **12 T** (`0.43 µH`) | `22 cm` (`8.5"`) |
| **10 m** | `28.1050 MHz` | `28.1076 MHz` | `31.0 MHz` | `120 pF` | `220 pF` | `0.35 µH` | `T37-6` (yellow) | **11 T** (`0.36 µH`) | `20 cm` (`8"`) |

- **Simulated 20 m Performance (`coil_q = 150`, QRPedia `filter_response`):**
  - Insertion loss @ `14.088 MHz`: **`-0.18 dB`**, Return loss: **`20.2 dB`**
  - 2nd harmonic (`28.175 MHz`): **`-27.6 dB`** filter rejection (plus square-wave even-harmonic symmetry `≈ -20 dBc` → `≈ -48 dBc` total)
  - 3rd harmonic (`42.263 MHz`): **`-47.5 dB`** filter rejection + `-9.5 dBc` square wave = **`-57.0 dBc` total** (`14 dB` margin beyond FCC Part 97.307(d)'s `-43 dBc` requirement!).

---

## 4. Split Bill of Materials (BOM)

### 4.1 Table A — JLCPCB Economic PCBA (Top-Side SMD Only)

*All LCSC part numbers verified against JLCPCB catalog on 2026-12-22/23 UTC. Only **4 Extended parts** (3 if Qwiic connector is builder-soldered or DNP); all passives, LDO, MOSFET, diodes, and LED are JLCPCB **Basic** or **Preferred** (`$0` extended loading fee).*

| Ref | Value / Description | MPN | Package | LCSC | JLCPCB Tier | Qty |
| :--- | :--- | :--- | :--- | :--- | :--- | :-: |
| `U2` | ATtiny3226 32KB/3KB AVR MCU | `ATTINY3226-XF` | `SSOP-20` | `C3235640` | Extended | 1 |
| `U4` | Si5351A 3-ch Clock Synth | `SI5351A-B-GTR` | `MSOP-10` | `C504891` | Extended | 1 |
| `U3` | 25 MHz ±500 ppb Clipped-Sine TCXO *(from `Si5351BCBreakout`)* | `OW2EL89CENUXK7YLC-25M` *(Alt: `3T025000VX` `C47018481` or `OW2EL89CEIUKWYYLC-25M` `C56451597`)* | `SMD3225-4P` | `C48888230` | Extended | 1 |
| `J3` | Qwiic / STEMMA QT 4-pin I2C (optional PCBA or DNP) | `SM04B-SRSS-TB(LF)(SN)` | `JST-SH-4P-RA` | `C160404` | Extended | 1 |
| `U1` | 3.3 V 200 mA LDO (`Iq = 1 µA`) | `XC6206P332MR-G` | `SOT-23-3L` | `C5446` | **Basic** | 1 |
| `Q1` | P-MOSFET High-Side Load Switch | `AO3401A` | `SOT-23` | `C15127` | **Basic** | 1 |
| `D1` | Dual Common-Cathode Schottky OR | `BAT54C` *(or Nexperia `C37704`)* | `SOT-23` | `C22466350` | **Preferred** | 1 |
| `D2` | 5.1 V 1 W Zener Shunt Clamp | `MM1W5V1` | `SOD-123` | `C22395526` | **Preferred** | 1 |
| `LED1` | TX / Status Indicator LED | `KT-0603R` (Red) *(or `KT-0805G` `C2297`)* | `0603` | `C2286` | **Basic** | 1 |
| `C_TCXO` | `10 nF` 50 V X7R (TCXO AC couple) | `0603B103K500NT` | `0603` | `C57112` | **Basic** | 1 |
| `C1..C7` | `100 nF` 50 V X7R (decoupling, `C_RF_DC`, `C_G_SS`, `C_DIV`) | `CC0603KRX7R9BB104` | `0603` | `C14663` | **Basic** | 7 |
| `C8..C10` | `4.7 µF` 25 V X5R (LDO Vin, Si5351, TCXO bulk) | `CL21A475KAQNNNE` | `0805` | `C1779` | **Basic** | 3 |
| `C11` | `10 µF` 25 V X5R (LDO Vout bulk) | `CL21A106KAYNNNE` | `0805` | `C15850` | **Basic** | 1 |
| `R1, R2` | `4.7 kΩ` 1% (I2C pull-ups on `3.3V_SW`) | `0603WAF4701T5E` | `0603` | `C23162` | **Basic** | 2 |
| `R3, R4` | `1 kΩ` 1% (`CLK1_CAL` series, `LED1` limiter) | `0603WAF1001T5E` | `0603` | `C21190` | **Basic** | 2 |
| `R5` | `10 kΩ` 1% (`Q1` soft-start gate series) | `0603WAF1002T5E` | `0603` | `C25804` | **Basic** | 1 |
| `R6` | `100 kΩ` 1% (`Q1` gate pull-up) | `0603WAF1003T5E` | `0603` | `C25803` | **Basic** | 1 |
| `R_DIV_TOP` | `2.2 MΩ` 1% (`VCAP` divider top) | `0603WAF2204T5E` | `0603` | `C22938` | **Preferred** | 1 |
| `R_DIV_BOT` | `1.0 MΩ` 1% (`VCAP` divider bottom) | `0603WAF1004T5E` | `0603` | `C22935` | **Basic** | 1 |
| `R_ATT2` | `0 Ω` jumper (Pi-attenuator bypass; `R_ATT1/3` DNP) | `0805W8F0000T5E` | `0805` | `C17477` | **Basic** | 1 |
| `R_LIM` | `22 Ω` 1% (`AUX_5V` supercap inrush limit) | `0805W8F220JT5E` | `0805` | `C17561` | **Basic** | 1 |

### 4.2 Table B — Builder Through-Hole Kit (1-Click DigiKey Cart + Toroids)

| Ref | Item | Suggested Part Number (DigiKey / Supplier) | Notes |
| :--- | :--- | :--- | :--- |
| `C_SUPER` | `5.0 F`, `5.4–5.5 V` Low-ESR Supercapacitor | Eaton `PHV-5R4H505-R` (horizontal, preferred for case) or Cornell Dubilier `DGH505Q5R5` / `DGH255Q5R5` | Must be `< 0.25 Ω` ESR! |
| `SOLAR` | `5.5–6.0 V` Mini Solar Panel | **Option 1 (Standard):** Seeed Studio `313070004` (`70 × 55 × 1.5 mm`, 5.5 V / 100 mA, DK `1597-313070004-ND`)<br>**Option 2 (Outdoor ETFE):** Adafruit/Voltaic `5856` (`66 × 66 × 3.1 mm`, 6 V / 120 mA, DK `1528-5856-ND`) | Both supported by parametric lid! |
| `J1` | Edge-Launch SMA Female (1.6 mm PCB) | Samtec `SMA-J-P-H-ST-EM1` *(same footprint as `Si5351BCBreakout`)* or Linx/Amphenol 1.6 mm edge-launch SMA | `7.2 mm` flange width |
| `C_LPF1..3` | Band-specific C0G/NP0 50 V Radial Caps (`5.08 mm` pitch) | TDK `FG28C0G1H...` / KEMET `C320C...J5G5TA` (20m default: `2× 220 pF`, `1× 390 pF`) | C0G/NP0 mandatory (no X7R in RF LPF!) |
| `L_LPF1..2` | Powdered-Iron Toroids + `#26 AWG` Magnet Wire | `2× T37-6` (30m–10m) or `2× T37-2` (40m) from `kitsandparts.com` or Amidon/DigiKey | Wind per §3.4 table |
| `SW1` | Tactile Pushbutton (optional) | Standard `6 × 6 mm` or `3 × 6 mm` through-hole/SMD tactile switch | Short-press = manual TX; boot-hold = CLI |
| `J2, J4, J5, J6` | 2.54 mm Pin Headers (`2×2`, `2×3`) | Standard breakaway 0.1" headers | `J5` UPDI, `J6` UART, `J2` Solar, `J4` Aux |
| *(Optional)* | Qwiic Weather Sensor + Cable | SparkFun/Adafruit **BME280** (or BMP280) Qwiic breakout + 50 mm Qwiic SH-4P cable | Auto-detected at boot (`0x76` / `0x77`) → OHFD Schema 2 Weather → `aprs.fi`! |
| *(Enclosure)* | M3 Hardware (4× Inserts + 4× Screws) | `4× M3 × 4 mm` or `M3 × 5 mm` brass heat-set threaded inserts (`~4.6 mm` OD, e.g., CNC Kitchen / Ruthex / McMaster `94180A331`) + `4× M3 × 12 mm` (or `14 mm`) stainless pan/socket-head screws | Clamps base + PCB + solar lid together |

---

## 5. PCB Layout & Mechanical Specification (KiCad)

### 5.1 Board Dimensions & Fabrication Defaults
- **Dimensions:** **`64.0 mm (X) × 50.0 mm (Y) × 1.6 mm (Z)`**, corner radius `2.5 mm`.
- **Origin Convention:** Place KiCad Auxiliary/Drill Origin at the **exact board center `(0.0, 0.0)`** (or document exact offset) so the parametric CAD script imports coordinates without eyeballing — matching Jason's `Si5351BCBreakout` SolidCraft workflow.
- **Stackup:** 2-layer FR-4, 1 oz Cu, **Blue solder mask**, White silkscreen, Lead-Free HASL (or ENIG).
- **Mounting Holes (4×, M3):** **`Ø 3.20 mm` NPTH** (standard M3 clearance hole) with **`Ø 8.0 mm` top & bottom component/copper keepout rings** (clears M3 screw heads and `Ø 8.0 mm` PETG heat-set insert bosses with zero trace risk) at symmetric coordinates:
  - `(X, Y) = (±27.0 mm, ±20.0 mm)` from board center (`54.0 × 40.0 mm` hole pattern; `5.0 mm` edge-to-center distance on all four edges → `3.4 mm` FR-4 web).

### 5.2 Zone Layout & Connector Coordinates (Board-Center Origin)
- **`+X` Edge (`X = +32.0 mm`):**
  - **`J1` (Edge-Launch SMA Female):** Centered at **`Y = 0.0 mm`** (`+X` edge). Reserve `8.8 mm` wide edge clearance (`Y = -4.4 .. +4.4 mm`) with zero top/bottom silkscreen/components in the flange solder zone.
- **`-X` Edge (`X = -32.0 mm`):**
  - **`J2` (`SOLAR+`/`GND`):** Near `(-25.0, +10.0)` (routed inboard so lid solar wires drop straight down into the enclosure without interfering with lid walls or M3 bosses!).
  - **`J4` (`AUX_5V`/`GND`):** Near `(-25.0, -10.0)`.
  - **`C_SUPER` (`5.0 F` Supercap):** Dedicated clear zone along the `-X` / upper-left interior (`~22 × 18 mm` keepout, clear of the `Ø 8.0 mm` M3 corner keepouts at `(-27.0, ±20.0)`) so horizontal `PHV-5R4H505-R` (`~21 × 17 × 9 mm`) or vertical `DGH505Q5R5` (`~18 × 10 × 21 mm`) sits flat with zero interference with the RF section.
- **`-Y` Edge (`Y = -25.0 mm`):**
  - **`J5` (`UPDI` 3-pin, `2.54 mm` pitch)** & **`J6` (`UART` 3-pin, `2.54 mm` pitch):** Grouped neatly along `-Y` (`Y = -20.5 mm`, well clear of the `X = ±27.0 mm` M3 corners) with `1.0 mm` test pads on the underside aligned to a 2.54 mm grid for Jason's pogo-pin pre-flashing jig!
  - **`J3` (`Qwiic` JST-SH 4-pin):** Oriented inward (or facing `+Y` interior space) so an optional Qwiic BME280 breakout mounts cleanly inside the PETG enclosure without cable kinking.
  - **`LED1`:** Placed at a known coordinate (e.g., `(-10.0, -20.5)`) aligned with an optional light-pipe hole in the PETG lid.
- **RF Layout Rules (`+X` half of PCB):**
  1. Unbroken solid **bottom-layer GND plane** underneath `U3` (TCXO), `U4` (Si5351A), Pi-attenuator, LPF, and SMA.
  2. Route `CLK0` → `C_RF_DC` → `R_ATT2` → LPF → `J1` as a short, straight **50 Ω grounded coplanar waveguide / microstrip** (`~2.8 mm` trace width on 1.6 mm FR-4 or `1.5 mm` with `0.35 mm` GCPW gap to top GND pour, stitched with GND vias every `3–4 mm`).
  3. Orient `L_LPF1` and `L_LPF2` at **90° orthogonal angles** and surround LPF shunt cap ground pads with multiple direct vias to the bottom GND plane.
  4. Keep the `2.2 MΩ / 1.0 MΩ` high-impedance `VCAP_ADC` node physically away from the RF LPF and `CLK0` trace (avoid RF rectification corrupting ADC readings).

---

## 6. 3D-Printable PETG Enclosure Specification (Self-Contained Package)

### 6.1 Fabrication & CAD Constraints
Tailored directly to Jason's proven **`Si5351BCBreakout` PETG workflow**:
- **Material & Printer:** **PETG** (UV- and weather-resistant for outdoor/porch/windowsill deployment), sliced for Elegoo Centauri Carbon 2 (or any standard 0.4 mm nozzle FDM printer): **`0.2 mm` layer height, 3 perimeters/walls, 15% gyroid/grid infill, 250 °C nozzle / 70 °C textured PEI bed, ZERO supports, ZERO brim**.
- **CAD Format:** Parametric source file (SolidCraft `.sc` preferred if available, or OpenSCAD `.scad` / CadQuery `.py`) with every PCB dimension (`BL=64.0`, `BW=50.0`, `CLR=0.4`, `HX=27.0`, `HY=20.0`, `PCB_HOLE_D=3.2`, `BOSS_OD=8.0`, `INSERT_HOLE_D=4.0`, `INSERT_DEPTH=6.0`, `SMA_Y=0.0`, `PANEL_W`, `PANEL_H`, `CAP_H`, etc.) defined as named parameters derived directly from the `.kicad_pcb` file.
- **Exports:** Watertight, print-oriented STLs (`sundial_base.stl`, `sundial_lid_70x55.stl`, `sundial_lid_66x66.stl`, optional `sundial_bme280_clip.stl`) verified watertight with zero intersecting geometry.

### 6.2 Mechanical Architecture (2-Piece Self-Contained Solar Puck)

```
       +---------------------------------------+
       |  [  Recessed Solar Panel (70x55 or  ] |  <-- Top of PETG Lid (flush + 1.2mm lip)
       |  [  66x66 ETFE) + RTV wire slot     ] |
  +----+---------------------------------------+----+
  |  Overlapping Rain-Shedding Lid Skirt (3.5 mm)   |
  |  +- - - - - - - - - - - - - - - - - - - - - -+  |  <-- 4x Ø8.0 mm bosses w/ M3 brass
  |  |  Supercap (horizontal)   T37 Toroids      |  |      heat-set inserts (16 mm headspace)
  |  |  ======================================== |===[ SMA ]  <-- Edge-launch SMA bay
  |  |  PCB (64 x 50 x 1.6 mm) on 2.8 mm shelf   |  |             (floor-to-top, 1.0 mm floor)
  |  |  [2.5 mm underside clearance]  [BME vent] |  |
  +--+-------------------------------------------+--+
     [ 4x M3 bottom counterbores + Mounting Ears ]
```

#### Base (`sundial_base.stl`)
1. **PCB Pocket & Shelf:** Board sits on a `2.8 mm` wide perimeter shelf (widened to `Ø 8.0 mm` circular pads around the four `(±27.0, ±20.0)` M3 screw columns) with `0.4 mm` clearance per side (`64.8 × 50.8 mm` inner pocket, `~70.0 × 56.0 mm` outer base) and `2.5 mm` underside clearance for through-hole solder tails (LPF caps, toroids, headers).
2. **M3 Screw Pass-Throughs (Bottom Entry):** Four `Ø 3.4 mm` clearance holes aligned at `(±27.0, ±20.0)` with underside counterbores (`Ø 6.2 mm` × `2.8 mm` deep) so `M3 × 12 mm` (or `M3 × 14 mm`) pan/socket-head screws sit flush below the base, pass cleanly through the PCB's `Ø 3.20 mm` mounting holes, and clamp into the lid's M3 heat-set inserts.
3. **Edge-Launch SMA Bay (`+X` wall, `Y = 0.0 mm`):**
   - **CRITICAL LESSON FROM `Si5351BCBreakout` v4:** Bay MUST open cleanly from a **`1.0 mm` bay floor** straight past the top wall edge (`8.8 mm` wide = `7.2 mm` SMA flange + `0.8 mm` solder margin per side). Do NOT leave a shelf ledge underneath the SMA flange or it will wedge the PCB upward and prevent the lid from seating!
4. **Internal Headspace:** `16.0 mm` from top of PCB to underside of lid ceiling (`~22 mm` external base height) — clears horizontal `PHV-5R4H505-R` (`~10 mm`), vertical `T37` toroids (`~11 mm`), and internal Qwiic BME280 breakout (`~7 mm`). Provide a parametric `TALL_CAP = true` toggle (`23.0 mm` headspace) for vertical `DGH505Q5R5` cans (`21 mm` tall).
5. **Mounting Provisions:** Two low-profile integral side/bottom mounting ears with `Ø 4.2 mm` screw holes AND `5.0 × 2.5 mm` zip-tie pass-through slots so Sundial straps effortlessly to a fiberglass mast, porch railing, fence post, or tripod.
6. **Weather & BME280 Labyrinth Vent:**
   - Optional downward-facing baffled louver slot (`12 × 3 mm` with internal rain-baffle wall) on the shaded bottom corner + snap-in shelf cradle for a standard 1"×1" (`25.4 × 25.4 mm`) SparkFun/Adafruit Qwiic BME280 breakout so outdoor temperature/humidity/pressure equilibrates without rain ingress or direct sunlight hitting the sensor die.
   - `Ø 2.5 mm` bottom condensate weep hole at lowest corner.
7. **Bench / Service Access:** Side wall includes a thin break-out / TPU-plug knockout window (`16 × 7 mm`) aligned with `J5`/`J6` (UPDI/UART) if desired, or keep walls fully sealed for outdoor deployment and remove the lid for reprogramming.

#### Lid (`sundial_lid_*.stl` — Print Face-Down or Recess-Up Support-Free)
1. **Integrated Solar Panel Pocket:**
   - **Variant A (`70 × 55 mm`, Seeed `313070004`):** Top face `76.0 × 61.0 mm` (clean `45°` support-free transition over the `70.0 × 56.0 mm` base!) with a `70.8 × 55.8 × 1.8 mm` recessed tray and a `10 × 4 mm` wire pass-through slot beneath the panel's solder pads (builder seals the panel perimeter and wire slot with neutral-cure silicone RTV or outdoor VHB tape).
   - **Variant B (`66 × 66 mm`, Adafruit/Voltaic `5856` ETFE):** Top face `72.0 × 72.0 mm` with a `66.8 × 66.8 × 3.3 mm` recessed tray.
2. **Weather-Resistant Closure & M3 Heat-Set Insert Bosses:**
   - Overlapping rain-shedding drip skirt (`3.5 mm` overlap over base top rim, `0.25 mm` radial clearance).
   - **Four M3 Heat-Set Threaded Insert Bosses:** Positioned directly at `(±27.0, ±20.0)` mm to land squarely on the PCB's four `Ø 8.0 mm` corner keepout rings and clamp the PCB firmly against the base shelf when fastened:
     - **Boss outer diameter:** **`Ø 8.0 mm`** (`2.0 mm` radial PETG wall around the pilot hole so melting in the insert never cracks or bulges the boss).
     - **Heat-set pilot hole:** **`Ø 4.0 mm`** straight bore (`0.4 mm` lead-in chamfer at tip), **`6.0 mm` deep** (sized for standard `M3 × 4 mm` or `M3 × 5 mm` knurled brass heat-set inserts, ~`4.6 mm` OD, with `1.0–2.0 mm` molten-plastic relief pocket at the bottom of the bore).
     - **Boss face height:** Stops cleanly at the top surface of the `1.6 mm` PCB (with `0.1 mm` pinch allowance) so tightening the four `M3 × 12 mm` (or `14 mm`) stainless screws from the underside locks both the PCB and the lid simultaneously!
3. **SMA Barrel Relief:** `10.0 mm` wide × `1.0 mm` deep pocket in the lid skirt directly above the SMA barrel (matching `Si5351BCBreakout` v3/v4).
4. **Status LED Viewport:** `Ø 2.0 mm` through-hole directly above `LED1` (can be plugged with a dab of clear silicone/hot-glue as a waterproof light pipe).
5. **Embossed Branding:** Crisp `0.6 mm` embossed **`SUNDIAL • OHFD`** text on the `-Y` sidewall.

---

## 7. Firmware Architecture Specification

### 7.1 Toolchain & Libraries
- **Platform:** Arduino IDE / PlatformIO with **`megaTinyCore`** (`ATtiny3226`, `5 MHz` internal clock, `BOD = 2.6V` Active / `Disabled` Sleep, `UPDI` programming via SerialUPDI).
- **Mandatory Etherkit Libraries (Arduino Library Manager / GitHub):**
  - **Etherkit `JTEncode` v1.6.0+** (`#include <JTEncode.h>` — `ohfd_encode_symbols`, `ohfd_payload_weather`, `ohfd_payload_beacon`, `ohfd_payload_short_text`).
  - **Etherkit `Si5351Arduino` v2.x** (`#include <si5351.h>` — `si5351.init(SI5351_CRYSTAL_LOAD_8PF, 25000000UL, tcxo_corr_ppb)`, `si5351.set_ms_source(...)`, `si5351.set_freq_manual(...)`, `si5351.drive_strength(...)`, `si5351.output_enable(...)`, `si5351.set_clock_pwr(...)`). Do **not** replace `Si5351Arduino` with a custom register-only driver; keep the sketch idiomatic to the Etherkit library ecosystem (matching `JTEncode`'s `OHFD_Beacon_Si5351.ino`).
  - **Minimal BME280/BMP280 I2C helper** (direct register read over `Wire`, ~1.2 KB flash, auto-detects `0x76` or `0x77` chip ID `0x60` BME280 / `0x58` BMP280; gracefully degrades to supercap-voltage-only telemetry if absent!).
- **Memory Budget (ATtiny3226: 32,768 B Flash / 3,072 B SRAM / 256 B EEPROM):**
  - Target Flash (with `JTEncode` + `Si5351Arduino` + `Wire` + BME280 + CLI): **`< 24 KB`** (`< 75%` of 32 KB).
  - Target Static + Stack SRAM: **`< 1,600 B`** (`< 52%` of 3 KB; `JTEncode` OHFD encoder uses `~126 B` stack + `172 B` symbol buffer).

### 7.2 Power-Aware State Machine (Zero Dawn-Latchup)

```mermaid
stateDiagram-v2
    [*] --> ColdBoot: Power-on / BOD Release (>2.6V)
    ColdBoot --> ConfigCLI: MODE_BTN held LOW or UART RX within 1.5s
    ColdBoot --> MeasureVCap: Normal autonomous boot
    ConfigCLI --> DeepSleep: 'exit' or 60s idle timeout
    DeepSleep --> MeasureVCap: RTC PIT Wake (32s) or MODE_BTN IRQ
    MeasureVCap --> DeepSleep: V_CAP < V_START (4.55V D30 / 4.80V D60/D120)
    MeasureVCap --> DeepSleep: Callsign == "N0CALL" (blink slow LED fault)
    MeasureVCap --> PowerOnRF: V_CAP >= V_START && interval elapsed
    PowerOnRF --> ReadSensors: Q1 ON (15ms settle) -> Probe BME280/BMP280
    ReadSensors --> CalTCXO: Enable Si5351 PLLA=700MHz, CLK1=15.625kHz
    CalTCXO --> EncodeAndTX: Measure 781 CLK1 ticks (~50ms), DISABLE CLK1
    EncodeAndTX --> PowerOffRF: 172 symbols CP-8FSK (abort if V_CAP < 3.55V)
    PowerOffRF --> DeepSleep: TWI0 off, SDA/SCL/PA3 LOW, Q1 OFF
```

### 7.3 Key Firmware Requirements
1. **Sleep & Wake Timing (`OSCULP32K` + PIT):**
   - Put all unused pins in `PORT_ISC_INPUT_DISABLE_gc` with pull-ups off.
   - Use `RTC.PITCTRLA` (`PERIOD_CYC32768_gc` × prescaler = `32 s` wake ticks) in `SLEEP_MODE_PWR_DOWN`.
   - Maintain a configurable minimum TX interval (`min_interval_sec`, default `180 s` = 3 min; if solar charging takes longer, transmits as soon as `V_CAP >= V_START`).
2. **Adaptive Tier Selection (Optional Auto-Tier Mode):**
   - Configurable fixed tier (`OHFD30`, `OHFD60`, `OHFD120`) OR **`AUTO` solar mode**:
     - If `V_CAP >= 4.85 V` and previous TX dropped `< 0.50 V` (strong sun / 5 F cap): cycle `OHFD30 → OHFD60` (or `OHFD120`).
     - If `4.55 V <= V_CAP < 4.85 V` (weak/cloudy light): transmit **`OHFD30`** (`27.52 s`, lowest energy `1.10 C`).
   - **Mid-Frame Brownout Guard:** Sample `VCAP_ADC` once per symbol (takes `< 50 µs` during the 160–640 ms symbol wait). If `V_CAP < 3.55 V`, immediately unkey `CLK0`, power down `3.3V_SW`, and return to `DeepSleep` (prevents garbled tail symbols or MCU reset).
3. **OHFD Telemetry Mapping:**
   - **Default (`Schema 2 — Weather`):**
     - `voltage_dv`: `(int16_t)round(v_cap_mv / 100.0)` (encodes `0.0–25.2 V` in `0.2 V` steps — e.g., `4.8 V` → `48`).
     - `temp_c`: BME280/BMP280 temperature in `°C` (`-45..+81 °C`), or `-128` (`N/A`) if no sensor attached *(optionally fall back to ATtiny3226 factory-calibrated internal die temperature sensor when flagged!)*.
     - `pressure_hpa`: BME280/BMP280 pressure (`920..1046 hPa`), or `-1` (`N/A`) if absent.
     - `humidity_pct`: BME280 RH (`0..100%`), or `-1` (`N/A`) if BMP280/absent.
     - `wind_kt`: `-1` (`N/A`).
     - `alarm_flags`: `bit 0` = low-voltage warning (`V_CAP_end < 3.8 V`), `bit 1` = cold-boot since last TX (`reboot` flag).
   - **Alternate (`Schema 0 — Beacon` or `Schema 4 — Short Text`):** Selectable via CLI (e.g., for POTA park tag `US-xxxx` or solar tag `SOLAR`).
4. **Frequency Accuracy & Sub-Band Spreading:**
   - Default calling dial table built in (`40m: 7044000`, `30m: 10145000`, `20m: 14085000`, `17m: 18106200`, `15m: 21085000`, `12m: 24926000`, `10m: 28105000`).
   - Tone 0 placed pseudo-randomly inside `DIAL + 2600 + [-75, +75 - bw] Hz` (seeded from ADC LSB noise + rolling `seq`) to avoid colliding with other beacons, with a bench toggle (`spread off`) for fixed `2600 Hz` center.
   - Exact integer centihertz tone stepping (`625`, `313`, `156` × `0.01 Hz`) via `PLLA = 700 MHz` manual Multisynth updates (zero PLL resets = glitch-free CP-8FSK).
5. **EEPROM Configuration & Zero-IDE UART CLI (`115200 8N1`):**
   - Stored in ATtiny3226 256-byte EEPROM with magic header + CRC-16:
     - `callsign[9]` (default `"N0CALL"` — **TX strictly inhibited while `N0CALL`**)
     - `ssid` (`0..15`, default `0`)
     - `grid6[7]` (default `"AA00aa"`)
     - `band` / `dial_hz` (default `14085000`)
     - `tier` (`30 | 60 | 120 | auto`, default `30`)
     - `schema` (`0 | 2 | 4`, default `2`)
     - `tag[7]` (for Schema 0/4)
     - `pwr_dbm` (`-30..+60`, default `10`)
     - `drive_ma` (`2 | 4 | 6 | 8`, default `8`)
     - `tcxo_corr_ppb` (`int32_t`, default `0`)
     - `v_start_mv` (default `4600`), `min_interval_s` (default `180`), `spread` (`1 | 0`, default `1`)
   - Interactive CLI commands: `show`, `call <CALL>`, `ssid <N>`, `grid <GRID6>`, `band <40m|30m|20m|15m|10m>`, `dial <HZ>`, `tier <30|60|120|auto>`, `schema <0|2|4>`, `tag <TEXT>`, `pwr <DBM>`, `drive <2|4|6|8>`, `corr <PPB>`, `vstart <MV>`, `interval <SEC>`, `cal` (10 s carrier for frequency check), `tx` (immediate one-shot burst), `sensor` (read VCAP + BME280), `save`, `defaults`, `exit`.

---

## 8. Deliverables & Acceptance Criteria (Agent Handoff Checklist)

The implementing agent shall deliver a clean repository (e.g., `etherkit/Sundial` or `NT7S/sundial-beacon`) containing:

1. **Hardware (`hardware/`):**
   - KiCad project (`sundial.kicad_pro`, `.kicad_sch`, `.kicad_pcb`) passing **0 ERC errors** and **0 DRC errors** against JLCPCB 2-layer rules.
   - JLCPCB production zip: Gerbers, drill files, `bom_jlcpcb.csv` (matching §4.1 LCSC codes), `cpl_jlcpcb.csv` (verified component rotations/polarities!).
   - `bom_digikey_builder.csv` ready for DigiKey BOM/cart import (matching §4.2).
   - Schematic PDF + 3D top/bottom renders (**blue solder mask**).
2. **Enclosure (`enclosure/`):**
   - Parametric CAD source (`.sc` or `.scad`/`.py`) referencing exact PCB coordinates from `.kicad_pcb`.
   - Watertight, print-ready STLs: `sundial_base.stl`, `sundial_lid_70x55.stl`, `sundial_lid_66x66.stl`.
   - Isometric assembly render showing PCB, supercap, toroids, SMA bay clearance, and solar lid fit.
3. **Firmware (`firmware/`):**
   - Complete `megaTinyCore` Arduino/PlatformIO project using **both `Etherkit JTEncode` v1.6.0+ and `Etherkit Si5351Arduino` v2.x**.
   - Verified compile size (`< 24 KB` Flash, `< 1.6 KB` SRAM) with zero warnings (`-Wall -Wextra`).
4. **Bench Verification Criteria (Prototype Bring-Up):**
   - [ ] **Sleep Current:** `≤ 6.0 µA` measured on `V_CAP` at `4.8 V` in `PWR_DOWN` (with `3.3V_SW` off and BME280 attached).
   - [ ] **Dawn Cold-Start:** Connect `0 V` discharged 5.0 F supercap to a `5.5 V / 5 mA` current-limited supply; verify smooth monotonic charge to `V_START` with zero brownout oscillation, followed by a clean OHFD30 transmission.
   - [ ] **Frequency & Spectral Purity:** 20 m output power `+9.0 to +10.5 dBm` into 50 Ω (`8 mA` drive); carrier accuracy `< ±10 Hz` at `14.0876 MHz` after `corr`; all harmonics `≤ -45 dBc` on spectrum analyzer / TinySA Ultra.
   - [ ] **Symbol Timing:** Decode an over-the-air / attenuated **OHFD120** (`110.08 s`) frame in **`ohfd-decode`** with `< 0.1` symbol timing error and zero CRC retries.
   - [ ] **Telemetry End-to-End:** Confirm decoded Schema 2 Weather packet reports accurate `V_CAP` (±0.2 V) and BME280 temp/pressure/humidity all the way to **`aprs.fi`** and **PSKReporter**.
   - [ ] **Enclosure Fit & M3 Heat-Set Inserts:** Print `sundial_base.stl` + `sundial_lid_*.stl` in PETG (no supports); melt `4× M3 × 4–5 mm` brass heat-set inserts cleanly into the `Ø 8.0 mm` lid bosses (`Ø 4.0 mm` pilot bores, zero wall cracking); verify PCB drops onto shelf with zero SMA flange interference, `4× M3 × 12–14 mm` screws pass smoothly through base + PCB into the inserts clamping the PCB rigidly, LED is visible, and solar panel nests cleanly inside lid recess.
