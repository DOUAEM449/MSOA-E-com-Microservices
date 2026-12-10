# Shipping validation evidence

The evidence consists of command transcripts from the Shipping validation on 10 December 2026. HTTP responses contain only demo and test data. The runtime excerpt omits transient readiness retries and the temporary broker’s credentials.

- [Docker build](build.txt) records the final build and the exported image tag.
- [Container and integration tests](runtime.txt) records the image inspection, running container, HTTP responses, RabbitMQ acknowledgement, Kafka events, SQLite persistence after recreation, and cleanup.
- [Test suite and Compose validation](checks.txt) records the pytest summary and Compose exit codes.

Terminal screenshots were not collected. The transcripts provide the local build, container, HTTP, and image-tag evidence. Docker Hub publication and download evidence remains pending the image owner’s authentication.
