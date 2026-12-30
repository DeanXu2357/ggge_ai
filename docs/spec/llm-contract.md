# The LLM contract

> Type: spec—the authoritative description of an implemented mechanism. Change it together with
> the code.

All LLM calls of the agent go through one contract, `Llm` in `src/ggge_ai_2/llm/contract.py`.
The loop does not know the provider of a model.

```text
loop.py ── Interpreter ── LlmInterpreter ─┐
        └─ survey ─ TextReader ─ LlmTextReader ─┴─ Llm ─┬─ FallbackLlm ── Llm, Llm, ...
                                                       ├─ ClaudeLlm
                                                       ├─ LlamaSwapLlm
                                                       └─ OllamaLlm
```

## Parts

- The caller owns the prompt, the image, the JSON schema and the check of the answer.
- The adapter owns the protocol of the provider, the sampling, the thinking setting and the
  `llm` span.
- `config/llm.yaml` owns the selection. `use` gives a list of model names for each caller, and
  `models` gives the setup of each name. `--llm-config` gives another file
  (`docs/spec/run-loop-options.md`).

## Failures

| Error | Meaning | `LlmInterpreter` | `LlmTextReader` |
|---|---|---|---|
| `LlmUnavailable` | the request failed, or the reply has another form | the run stops | no lines |
| `LlmIncomplete` | the model refused, or the answer has no end | no known screen | no lines |

`LlmInterpreter` does not change `LlmUnavailable` to "no known screen", because the recovery
then taps the screen.

## Fallback

A list with more than one name gives a `FallbackLlm`. It asks the models in their order, and it
goes to the next one after each of the two errors. Each request starts at the first model. The
last error comes out when no model gives a whole answer.

An answer that is whole but wrong does not start the fallback. Examples are the screen
`unknown` and a text with a Simplified Chinese form.

## Reads during the survey

`BackgroundTextReader` reads the crops of a unit in its threads when the visit of the unit ends.
The survey goes on at the same time. After the survey, the loop waits for the reads that are not
complete.

- `text_reader_workers` in `config/llm.yaml` is the number of threads. All threads use the
  same `Llm`.
- A thread only returns its answer. The thread of the loop writes the crops, the result file and
  the stage store. It writes the result and the store one time, after all reads.
- The kind and the pixels of a crop identify its read. A second visit reads only the crops that
  changed, and an old answer cannot replace a new one.
- A crop without a usable answer is asked again after the survey, at most three times in total.
- At the end of a run, the reads that did not start are dropped.

## Start of a run

`run_loop_v2.py` checks the interpreter and the text reader, and it does not start when one of
them is not ready. A `FallbackLlm` checks only its first model, so a run can start while a
fallback is down. The check sends no request to a model: it looks for the API key of Anthropic,
or for the model in the list of the local server.

## llama-swap

- The request names the model, and llama-swap loads it. The timeout includes that load.
- The adapter sends `thinking_budget_tokens: 0`, so the model gives only the answer. The thinking
  makes a short answer slow, and it uses the limit of the answer.
