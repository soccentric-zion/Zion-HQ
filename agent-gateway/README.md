# agent-gateway

The gRPC endpoint devices connect to (`AgentLink.Connect`, port 50051). The protocol is `proto/zionhq/agent.proto`; after changing it run `make proto` and commit the result. A test fails if the generated modules are stale.

## Settings
Shared settings (database, storage, `ZIONHQ_ENV`) are the API's. These are the gateway's own:

| Variable | Meaning |
|---|---|
| `ZIONHQ_GATEWAY_TLS_CERT_FILE`, `ZIONHQ_GATEWAY_TLS_KEY_FILE` | PEM chain and key. Required unless `ZIONHQ_ENV=dev`. Reloaded when the files change. |
| `ZIONHQ_GATEWAY_CONFIG_SIGNING_PUBLIC_KEY_FILE` or `..._PUBLIC_KEY` | Ed25519 public key (PEM, or base64 of 32 bytes) given to devices at pairing. Required unless `ZIONHQ_ENV=dev`. Make it with `openssl pkey -in KEY -pubout`. |
| `ZIONHQ_GATEWAY_FIRST_FRAME_TIMEOUT_S` | Time to finish TLS and authenticate (10) |
| `ZIONHQ_GATEWAY_MAX_FRAME_BYTES` | Largest frame accepted (4 MiB) |
| `ZIONHQ_GATEWAY_FRAMES_PER_S`, `ZIONHQ_GATEWAY_FRAME_BURST` | Read rate per device (200, 400). A faster device is slowed down, not disconnected. |
| `ZIONHQ_GATEWAY_COMMAND_RESEND_S`, `ZIONHQ_GATEWAY_CONFIG_RESEND_S` | Repeat interval on an open stream (60, 300) |

## Behaviour devices rely on
- **Pairing errors** are `code: text`. Codes: `token_unknown`, `token_used`, `token_expired`, `device_not_pairable`.
- **Durable frames** (`seq` above 0) are acked after the database commit. Send them in `seq` order, starting with the oldest one held; an ack covers everything before it. A frame that can never be stored is acked and kept in `device_frame_receipt` with the reason.
- **Commands** are sent at least once with the same `command_id`: on connect, within about a second of being queued, and again until a `CommandAck`. The first ack counts.
- **Config** is sent after `DeviceIdentity` (or 10 s), newest revision only.
- **`LogUploadRequest`** with the same `request_ref` gets a new URL for the same object.
- **Stream end status:** `UNAUTHENTICATED` means pair again; `ABORTED` means a newer stream from this device took over; `UNAVAILABLE` means retry.

Any number of gateways can run against one database.

## Simulated device
```bash
cd agent-gateway
python -m test_client.client pair hq.example.com:50051 TOKEN --state dev.json --ca ca.crt
python -m test_client.client run hq.example.com:50051 --state dev.json --ca ca.crt --fault OVERTEMP
```
It answers every command and config push. `run --help` lists options for failing updates and dropped links. Use `--insecure` for a dev gateway without a certificate.
