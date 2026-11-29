## Contributing

Contributions to Thermal Atlas are welcome. For substantial changes, open an issue first so the scope and scientific assumptions can be discussed before implementation.

### Development setup

1. Fork and clone the repository:

   ```bash
   git clone https://github.com/ranajahanzaib/parking-lot-heat-exposure.git
   cd parking-lot-heat-exposure
   ```

2. Install the Python and web dependencies, then acquire the parking data:

   ```bash
   make setup
   make ingest
   ```

3. Start the API and web application with `make dev`. The atlas is available at `http://localhost:3000`.

### Changes and pull requests

- Keep data sources, acquisition dates, processing choices, and measurement limitations explicit.
- Do not present synthetic values as observations or infer temperature from optical imagery.
- Add or update tests for analytical changes.
- Run `make test`, `make lint`, and `make build` before opening a pull request.
- Describe the change, evidence, limitations, and data or dependency changes in the pull request.
- Do not commit downloaded datasets, processed rasters, credentials, local environment files, or generated build output.

Report defects and propose improvements through the repository's issue templates. See the [Code of Conduct](CODE_OF_CONDUCT.md) before participating.
