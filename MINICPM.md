# MiniCPM in OrgStandardsBot

OrgStandardsBot is a **MiniCPM-native compliance RAG application**. The model
writes the answer; the application supplies the standards, retrieval and the
citation contract.

## Models

| Role | Model | Why |
|---|---|---|
| Default reader | [`openbmb/MiniCPM5-1B`](https://huggingface.co/openbmb/MiniCPM5-1B) | Smallest MiniCPM5; 131,072-token context; Apache-2.0; standard `LlamaForCausalLM`, so no `trust_remote_code`; runs through Ollama/GGUF on modest hardware. |
| Stronger local reader | [`openbmb/MiniCPM5-2B`](https://huggingface.co/openbmb/MiniCPM5-2B) | 2.52B total; same 131,072 context and Apache-2.0 terms; better clause reading at higher memory cost. |
| Retrieval | [`openbmb/MiniCPM-Embedding-Light`](https://huggingface.co/openbmb/MiniCPM-Embedding-Light) | 1024-dim dense embeddings; set `EMBEDDING_FAMILY=minicpm` and re-ingest. Check the upstream card for its licence. |
| Optional pipeline | [OpenBMB UltraRAG](https://github.com/OpenBMB/UltraRAG) | Apache-2.0 MCP RAG framework; the same flow is expressed in [`ultrarag/`](ultrarag/README.md). |

Model facts above are from the OpenBMB model pages and the current model catalog;
re-check the upstream card before pinning a deployment.

## Default runtime

```bash
ollama pull hf.co/openbmb/MiniCPM5-1B-GGUF
ollama create orgstandardsbot -f Modelfile
```

`Modelfile` is the stock MiniCPM5-1B GGUF with the OrgStandardsBot system prompt,
the model's chat template and stop tokens, `num_ctx 8192` and temperature 0.2.
No fine-tune is required: the retrieval layer, citation gate and refusal path are
the product. A 2B reader can be substituted by changing the `FROM` line and
`LLM_MODEL`.

MiniCPM5 uses `min_p=0.0`; llama.cpp's default `0.05` can trap small models in
repetition loops. The app's generation path pins the intended sampling settings.

## What MiniCPM is not doing here

- It is **not** the source of truth. It answers only from retrieved excerpts.
- It is **not** trusted to verify its own citations. `backend/app/rag/citations.py`
  checks clause numbers and quantities against the raw text; a failed check
  regenerates or refuses.
- It is **not** a certifier. Outputs are guidance, not certification advice.

## Hardware and quality

- 1B is the default for CPU-adjacent/Ollama deployment; 2B is the stronger local
  option. See [MINICPM5_2B_OPTIPLEX.md](MINICPM5_2B_OPTIPLEX.md) and
  [MINICPM_OPTIMISATION_RESULTS.md](MINICPM_OPTIMISATION_RESULTS.md) for measured
  hardware notes.
- Evaluation is model-assisted and still preliminary. See
  [evals/synthetic/NINETY_PATH.md](evals/synthetic/NINETY_PATH.md) and
  [ACCURACY.md](ACCURACY.md) for scores and caveats. Do not quote a single
  aggregate as a release guarantee.

## Attribution

MiniCPM5-1B and MiniCPM5-2B are Apache-2.0 models from OpenBMB. Their weights
are not modified by this repository. See [NOTICE](NOTICE) for the attribution
statement and links to the upstream licences.
