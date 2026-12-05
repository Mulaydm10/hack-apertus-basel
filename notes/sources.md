# Source register (only these may be cited in answers)

| Source ID | Publisher | Title | URL (opened) | Retrieved | Licence / terms | Used for |
|---|---|---|---|---|---|---|
| TODO(Dhruv) | BAG | | | | | franchise, Selbstbehalt, annual cap |
| TODO(Dhruv) | CSS | | | | | official information, contact for handover |

## Models and libraries (copy into `technical_report.md`)
| Component | Name + version | Licence | Dev or runtime | Receives data | Limitations |
|---|---|---|---|---|---|
| LLM | Apertus v1.5, size TODO(Dhruv) | TODO(Dhruv) | runtime | transcript text, via Keera | |
| ASR | TODO(Dhruv) | | runtime | audio, local | dialect variance |
| Coding assistant | Claude Code (Anthropic) | proprietary service | development only | repo content | not part of the product |
| ASR (runtime, local) | Flix-AI flix-swissgerman-full (Whisper large-v3 fine-tune), MLX 8-bit | Apache-2.0 | runtime | audio, local, never stored | dialect variance; see speech LOG |
| Dialect detector | own heads on Flix encoder layer 24 (`speech/models/dialect_bern*.npz`), trained on ASGDTS | MIT (data) | runtime | audio, local | about 9 % false switches |
| TTS (runtime, local) | Piper; SwissDial voices de_CH-swissdial_be/zh/lu-medium (d41k4n/piper-swissdial), Thorsten (hd) | **CC-BY-NC-4.0** (SwissDial) | runtime | answer text, local | German only; FR/IT/EN use the browser voice |
