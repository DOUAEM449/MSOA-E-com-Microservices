# Shipping validation evidence

The evidence consists of command transcripts from the Shipping validation on 10 December 2026. HTTP responses contain only demo and test data. The runtime excerpt omits transient readiness retries and the temporary broker’s credentials.

- [Docker build](build.txt) records the final build and the exported image tag.
- [Container and integration tests](runtime.txt) records the image inspection, running container, HTTP responses, RabbitMQ acknowledgement, Kafka events, SQLite persistence after recreation, and cleanup.
- [Test suite and Compose validation](checks.txt) records the pytest summary and Compose exit codes.

- [Docker Hub publication and anonymous download](publication.txt) records the local tag, successful push and pull, public repository and tag checks, and independent verification of all Linux amd64 image layers.
- [Docker Hub Tags screenshot](docker-hub-tags.png) shows version `1.0` and `linux/amd64` in a signed-out browser.
