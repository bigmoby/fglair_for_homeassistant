# FGLair&trade; integration for homeassistant

[![GitHub Release][releases-shield]][releases]
![Project Stage][project-stage-shield]
[![License][license-shield]](LICENSE.md)

![Maintenance][maintenance-shield]
[![GitHub Activity][commits-shield]][commits]

[![Donate](https://img.shields.io/badge/donate-BuyMeCoffee-yellow.svg)](https://www.buymeacoffee.com/bigmoby)

![FGLAIR_LOGO](FGLair_logo.png)

This is a platform to support Fujitsu General Airconditioners under Climate component of Home Assistant. The Python supporting library for accessing the FGLair&trade; API is located at: https://github.com/bigmoby/pyfujitsugeneral/

## Sample UI:

![UI_SCREENSHOT1](Capture.PNG)
![UI_SCREENSHOT2](Capture2.PNG)

## Installation

### Manual

1. Create this directory path `custom_components/fglair_heatpump_controller/` if it does not already exist.

2. Download the all `custom_components/fglair_heatpump_controller/` files from the repo and place it in the directory mentioned in previous step.

### HACS

1. Add this repository to HACS:

```
https://github.com/bigmoby/fglair_for_homeassistant
```

2. Search for the `FGLair integration for homeassistant` integration and choose install.

3. Reboot Home Assistant.

## Usage:

In Home Assistant->Settings->Device & services->Integration menu add the new integration FGLair and configure it.

Please, use your FGLair app username/password and region your FGLair account is registered (choose one of `region`: `eu`, `cn` or `us`). For `tokenpath` field you could leave the default value `token.txt`. You could set a proper `temperature_offset`, default will be `0`.

Attention: please, remove from `configuration.yaml` any previous FGLair installation setup.

## Features

- **HVAC Modes**: Heat, Cool, Auto, Dry, Fan Only, Off
- **Fan Speeds**: Auto, Low, Medium, High, Quiet
- **Preset Modes**: Economy, Boost, Away (Min Heat)
- **Temperature Control**: Adjustable target temperature with offset support
- **Vertical Swing**: Full vertical swing control with position settings
- **Horizontal Swing**: Independent horizontal swing control (requires Home Assistant 2024.12+ and compatible air conditioner)
- **Reliable login**: one shared client for all units that reuses the stored token; logins are throttled (one at a time, a fresh login is shared, after a failed login the next attempt waits 2 min, then 4, 8 ... up to 30 min). If the cloud is not reachable at startup, the integration reports "not ready" and Home Assistant retries by itself
- **One poll for all units**: the integration polls the FGLair cloud once a minute for all units together (the climate entities do not poll by themselves)
- **Availability**: a climate entity is unavailable when the last poll is older than 10 minutes or the unit has not reported to the cloud for more than 10 minutes before that poll
- **Device per air conditioner**: the climate entity and its sensors share one device (name and model of the unit): `Indoor temperature`, `Outdoor temperature` (if the unit measures it), the diagnostic sensors `Error code` and `Operation status`, the binary sensor `Cloud connection` (off when Home Assistant cannot read the unit from the FGLair cloud) and the binary sensor `Unit connection` (off when the unit itself has stopped reporting to the cloud; the climate entity is then unavailable too). Translations in English, Italian, German, Dutch, Spanish and French
- **Diagnostics download**: *Download diagnostics* on the integration contains the raw FGLair cloud properties of every unit (name, direction, value, last update), for troubleshooting. The login and the access token, the serial numbers (units are numbered), the text values (names given in the app, network data and the like; model and firmware versions are kept) and the values of other sensitive properties are redacted

## Develop

### Quick Start

Setup the development environment:

```bash
make setup
```

Or manually:

```bash
./scripts/setup
```

### Available Commands

Use the Makefile for common development tasks:

```bash
make help          # Show all available commands
make setup         # Setup development environment (run this first!)
make test          # Run tests
make test-coverage # Run tests with coverage report
make lint          # Run linting tools
make format        # Format code
make check         # Run all checks (lint + test)
make clean         # Clean up temporary files
make install-dev   # Install in development mode
make develop       # Start development server (requires setup first)
make ci            # Run CI pipeline locally

# Pre-commit system
make pre-commit-install          # Install pre-commit hooks
make pre-commit-uninstall        # Uninstall pre-commit hooks
make pre-commit-run              # Run pre-commit on all files
```

**Note**: Make sure you have run `make setup` before using `make develop`, otherwise you may get an error because the `hass` command will not be available.

### Development Tools

This project includes development tools for code quality and testing:

#### Pre-Commit Hooks

Install pre-commit hooks to automatically run checks before commits:

```bash
make pre-commit-install  # Install pre-commit hooks
```

The pre-commit configuration includes:

- ✅ Code formatting with ruff
- ✅ Linting with ruff and flake8
- ✅ Type checking with [ty](https://github.com/astral-sh/ty)
- ✅ Test execution with pytest
- ✅ Coverage checking (minimum 100%)

#### Manual Commands

Activate virtual environment:

```bash
source venv/bin/activate
```

Run tests:

```bash
python -m pytest tests/ -v
```

Run linting:

```bash
pre-commit run --all-files
```

Start development server:

```bash
./scripts/develop
```

### Dependencies Structure

- `requirements.txt` - Core runtime dependencies
- `requirements.test.txt` - Testing and development dependencies
- `pyproject.toml` - Project metadata and optional dependencies

The project uses:

- **pyfujitsugeneral==2.0.36** - Core API client for FGLair
- **aiofiles>=25.1.0** - Async file operations
- **pytest-homeassistant-custom-component** - Testing framework for HA integrations
- **ruff** - Fast Python linter and formatter
- **ty** - Static type checker
- **pre-commit** - Git hooks for code quality

## Known issues and missing features:

- [x] Logging needs to be implemented
- [x] The "powerful" functionality is implemented via the preset selections in the UI
- [x] Independent horizontal swing control (Home Assistant 2024.12+)
- [ ] There are some other functionalities in the A/C which currently is not implemented.
- [ ] Possibility to add external temperature sensor

##

\*\* "FGLair" is a trademark of FUJITSU GENERAL LIMITED.

[releases-shield]: https://img.shields.io/github/release/bigmoby/fglair_for_homeassistant.svg
[releases]: https://github.com/bigmoby/fglair_for_homeassistant/releases
[project-stage-shield]: https://img.shields.io/badge/project%20stage-production%20ready-brightgreen.svg
[license-shield]: https://img.shields.io/github/license/bigmoby/fglair_for_homeassistant
[maintenance-shield]: https://img.shields.io/maintenance/yes/2026.svg
[commits-shield]: https://img.shields.io/github/commit-activity/y/bigmoby/fglair_for_homeassistant.svg
[commits]: https://img.shields.io/github/commits/bigmoby/fglair_for_homeassistant
