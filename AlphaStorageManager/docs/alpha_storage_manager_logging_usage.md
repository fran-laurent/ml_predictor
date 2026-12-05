# Logging Usage Guide for AlphaStorageManager as a Subproject

This guide explains how to configure and use logging for the AlphaStorageManager package when it is used as a submodule or subproject within a larger Python application or repository. The goal is to ensure that logs from AlphaStorageManager are isolated and configurable independently from the main project.

---

## 1. Logger Namespace

AlphaStorageManager uses the logger namespace `alpha_storage_manager` and its submodules (e.g., `alpha_storage_manager.downloader`, `alpha_storage_manager.uploader`, etc.). This allows you to control log output for this package without affecting the main application's logging configuration.

---

## 2. Setting Log Level and Handlers for AlphaStorageManager Only

You can configure logging for AlphaStorageManager in your main application (or test harness) as follows:

```python
import logging

# Set log level and handler for AlphaStorageManager only
alpha_logger = logging.getLogger("alpha_storage_manager")
alpha_logger.setLevel(logging.INFO)  # or DEBUG, WARNING, etc.

# Add a handler if needed (e.g., StreamHandler, FileHandler)
handler = logging.StreamHandler()
formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
handler.setFormatter(formatter)
alpha_logger.addHandler(handler)

# Optionally, prevent log propagation to the root logger
alpha_logger.propagate = False
```

- **Note:** Submodules (e.g., `alpha_storage_manager.downloader`) will inherit this configuration unless overridden.

---

## 3. Where to Configure Logging (Main Project vs. Subproject)

**Important:** Logger configuration for AlphaStorageManager (the subproject) should be performed in your main project (e.g., `MainProject`).

- The subproject only acquires loggers by name and emits log messages. It does NOT set up handlers, levels, or formatting by default.
- The main project is responsible for configuring how logs from the subproject are handled, formatted, and where they are output.
- This ensures you can keep the subproject's logs isolated, at a different level, or output to a different destination than your main project logs.

### Example: MainProject Configuring Logging for AlphaStorageManager

Suppose you have this project as a dependency in your `MainProject`:

```python
# main.py in MainProject
import logging
from alpha_storage_manager.downloader import AlphaDownloader

# Configure logging for MainProject
main_logger = logging.getLogger()
main_logger.setLevel(logging.WARNING)

# Configure logging for the subproject (AlphaStorageManager)
alpha_logger = logging.getLogger("alpha_storage_manager")
alpha_logger.setLevel(logging.DEBUG)  # More verbose for subproject
handler = logging.StreamHandler()
handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
alpha_logger.addHandler(handler)
alpha_logger.propagate = False  # Prevent subproject logs from going to root/main handlers

# Use AlphaDownloader as usual; logs will be handled as configured above
ad = AlphaDownloader(...)
ad.download(...)
```

- **Result:** Logs from AlphaStorageManager will be output at DEBUG level (with your chosen formatting), while logs from MainProject will only show WARNING and above.
- You do NOT need to import or reference the subproject's logger directly—just configure it by name in your main project.

---

---

## 4. Best Practices

- Always use the `alpha_storage_manager` logger namespace for isolation.
- Use `propagate = False` if you want to prevent logs from being handled by the root logger.
- Configure handlers (e.g., file, stream) as needed for your use case.
- You can set more granular log levels for submodules (e.g., `alpha_storage_manager.downloader`).

---

## 5. Troubleshooting

- If you see duplicate logs, ensure `propagate` is set to `False` on the AlphaStorageManager logger or its submodules.
- If you do not see logs, check that you have at least one handler attached to the `alpha_storage_manager` logger and that the log level is not too high.

---

## 5a. Note for Test Authors

When writing or updating tests for AlphaStorageManager, ensure that you:
- Patch or mock loggers using the correct namespace (e.g., `alpha_storage_manager.downloader`) if you need to intercept log output.
- Use robust assertions that check for log messages in both logger output and stderr, as log handler configuration may vary between environments.
- The package’s tests now follow this pattern to ensure reliable log-related assertions.

---

## 6. Resetting Logger State in Tests

When running tests, the project uses a pytest fixture to reset all `alpha_storage_manager` loggers before and after each test. This ensures test isolation and prevents log configuration leakage.

---

For more details, see the [Python logging documentation](https://docs.python.org/3/library/logging.html).
