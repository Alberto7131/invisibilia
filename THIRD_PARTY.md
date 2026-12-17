# Third-party software and data

Invisibilia itself is released under the [MIT licence](LICENSE). It bundles no third-party
code: no vendored libraries, fonts, icon sets, scripts or stylesheets. Everything under
`src/`, `tests/` and `docs/` (including the icon and screenshots) was written for this
project and is covered by the same licence.

## Runtime dependencies

Installed from PyPI, not redistributed in this repository. All are under permissive,
OSI-approved licences.

| Package | Licence |
| --- | --- |
| [FastAPI](https://github.com/fastapi/fastapi) | MIT |
| [Uvicorn](https://github.com/encode/uvicorn) | BSD-3-Clause |
| [SQLAlchemy](https://github.com/sqlalchemy/sqlalchemy) | MIT |
| [Jinja2](https://github.com/pallets/jinja) | BSD-3-Clause |
| [python-multipart](https://github.com/Kludex/python-multipart) | Apache-2.0 |
| [cryptography](https://github.com/pyca/cryptography) | Apache-2.0 OR BSD-3-Clause |
| [itsdangerous](https://github.com/pallets/itsdangerous) | BSD-3-Clause |

Development only: pytest (MIT), httpx (BSD-3-Clause), aiosmtpd (Apache-2.0), Ruff (MIT).

The Docker image is built on the official `python` image; see that image's own notices for
the licences of the operating system packages inside it.

## Bundled data

`src/invisibilia/data/brokers.ca-registry.json` is derived from the California Data Broker
Registry, a public record published by the California Privacy Protection Agency. It is
factual registration data filed by the brokers themselves; this project claims no rights
over it and is not affiliated with or endorsed by the agency. See
[docs/brokers.md](docs/brokers.md).
