# RabbitMQ

The `familyplan.events` topic exchange, `analytics.budget-events` durable queue, and binding are declared by the Budget publisher and Analytics consumer at startup/first publish. Credentials are provided through `RABBITMQ_USER` and `RABBITMQ_PASSWORD` in the root `.env` file. See `../../docs/rabbitmq-events.md` for the event contract and flow.
