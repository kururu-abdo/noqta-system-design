# CI

Add this as `.github/workflows/ci.yml` in the repository (kept here as documentation so the design repo itself stays workflow-free):

```yaml
name: CI
on:
  push:
    branches: [main]
  pull_request:
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Run prototype tests
        run: python -m unittest discover -s prototype/tests -v
```
