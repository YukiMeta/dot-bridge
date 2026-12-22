# Bridge behavior and reliability

## Current evidence versus public implementation

An isolated personal bridge pilot has received WeChat text and voice messages with transcripts, triggered the same Dot on inbound events, returned text and an image through the connector, and renewed an event subscription. The server accepted outbound sends; a server acceptance is not proof of phone delivery. Three consecutive voice events failed to wake the agent despite successful transcription; they were recovered by reading the pending queue. The pilot is not part of this public repository yet. The public repo contains the offline retrieval and routing prototype.

## Proposed contract

| Stage | Required behavior | Verification |
| --- | --- | --- |
| Inbound | Keep a stable message ID and preserve authorized attachments; voice transcription separated from trigger delivery | Three back-to-back voice messages, compare IDs and text |
| Queue | Renew lease while processing, recover unread events, deduplicate completed items and uncertain sends | Simulate callback failure, duplicate and restart |
| Context | Related incoming messages extend active task; unrelated jobs queue; explicit stop cancels the relevant task | Follow-up and stop tests, including concurrent messages |
| Output | Short paragraphs, separate numbered lines, plain text fallback; no unexpected interruption by long output | Inspect on phone; confirm final replies versus acknowledgments |
| Media | Track attachments separately, return only after user request; distinguish uploaded versus received | Image, document, video, voice tests independently |
| Storage | Opt-in original preservation, provenance and retrieval, export/delete; avoid reading native history or favorites by default | Cross-day find original, delete/export and failure modes |

The production pilot showed that a successful transcript does not guarantee that an event reached the agent. A reliable version requires delivery acknowledgment, retry with backoff, pending queue recovery and rate-limit diagnostics. Avoid parallel subscriptions that can create duplicate replies. Monitor actual received-to-replied latency and queue age. Installers, automatic recovery and cross-day retrieval remain unverified in the public version.
