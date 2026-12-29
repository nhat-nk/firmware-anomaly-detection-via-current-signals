# Firmware Anomaly Detection via Current Signals

**English** | [Tiếng Việt](README.vi.md) | [简体中文](README.zh-CN.md)

Detects changes in the behaviour of embedded firmware by analysing the supply current of the device from the outside. The method needs no agent, debug port or memory access on the monitored device.

> **Status: early development.** The repository currently contains the Python project skeleton and environment tests. No measurements have been taken and no detection results are available yet. The sections below describe the planned design.

## Overview

Firmware that does something different usually consumes current differently. This project asks whether that difference can be detected reliably:

> Can supply current reveal that firmware has changed its behaviour in new measurement sessions, while tolerating normal variation caused by legitimate load?

The focus is on **data analysis and anomaly detection**. The hardware is a low-cost measurement setup built from off-the-shelf modules.

## System design

```mermaid
flowchart LR
    PSU["5 V supply"] --> SENSOR["INA226 current sensor"]
    SENSOR --> DUT["ESP32-S3: monitored device"]
    SENSOR -- "I2C" --> LOGGER["ESP32-S3: logger"]
    LOGGER -- "USB serial" --> PC["PC: analysis pipeline"]
    PC --> OUT["Alerts and reports"]
```

| Stage | Purpose |
|---|---|
| Acquisition | A separate logger board samples the current, so the monitored device never measures itself |
| Quality checks | Find lost samples, timing errors, sensor saturation and logger restarts before any analysis |
| Feature extraction | Summarise fixed time windows of the current signal |
| Detection | Score each window against a model of normal behaviour |

## Detection methods

Both methods learn from normal firmware only and are compared on the same data.

| Method | Role |
|---|---|
| Robust z-score (median and MAD) | Simple statistical baseline |
| Isolation Forest | Machine learning method |

Training, calibration and test data come from different measurement sessions and days, so windows from one session never appear in two sets. The main metrics are false alarms per hour and detection rate per session.

## Roadmap

- [x] Project skeleton, pinned dependencies, environment tests
- [ ] Session reader and data quality checks
- [ ] Session plots and quality report
- [ ] Logger firmware and test firmware
- [ ] Data collection and evaluation
- [ ] Live demonstration

## Getting started

Requires Windows and Python 3.14. Run the commands from the repository root:

```powershell
py -3.14 -m venv ..\local\venv
..\local\venv\Scripts\python.exe -m pip install -r requirements.lock -e .
..\local\venv\Scripts\python.exe -m pytest
```

See [docs/SETUP.md](docs/SETUP.md) (in Vietnamese) for details and troubleshooting.

## Repository structure

```text
src/firmware_anomaly_detection/   Python package
tests/                            Automated tests
docs/                             Setup guide
requirements.lock                 Exact dependency versions
```

## Scope and limitations

- Experiments use only boards owned by the author and test firmware written for this project. No real malware is involved.
- In the experiments, the test firmware also outputs a timing marker used to check the measurements. The marker is not a detection feature.
- The system detects a **change in behaviour**. It does not decide whether the change is malicious.
- This is a student research project, not a security product.

## License

Released under the [MIT License](LICENSE).
