# Contributing to OpenFetch

Thank you for your interest in contributing to OpenFetch! We welcome contributions of all types: bug fixes, documentation, new features, and especially new dataset connectors!

## Getting Started

1. **Fork the Repository**: Create a fork of OpenFetch on GitHub.
2. **Clone Locally**:
   ```bash
   git clone https://github.com/YOUR-USERNAME/OpenFetch.git
   cd OpenFetch
   ```
3. **Set Up the Development Environment**:
   We use **Poetry** for dependency management.
   ```bash
   poetry install
   ```
   This will install all core package dependencies, as well as test dependencies like `pytest` and linter helpers like `ruff`.

## Adding a New Connector

If you want to add support for a new public dataset:
1. Review the [Plugin Author Guide](plugin_author_guide.md).
2. Create a new directory under `openfetch/connectors/your_dataset/`.
3. Implement a subclass of `BaseConnector` in `connector.py`.
4. Register your connector inside `openfetch/core/registry.py` under the `initialize_registry` function.
5. Provide relevant unit tests in the `tests/` directory.

## Testing Your Changes

We use `pytest` for all automation verification. Please write tests for any new features or bug fixes.
To run the test suite:
```bash
poetry run pytest
```

To run linting checks:
```bash
poetry run ruff check .
```

## Pull Request Guidelines

- Ensure your code passes all linter checks and existing tests run successfully.
- Keep pull requests focused on a single change or feature.
- Update documentation and write a clear, descriptive PR summary.
