// Package multiaccount implements the claude-code-multi-account spec: where Claude Code
// accounts live on disk (Part A) and optional building blocks for tools (Part B).
//
// A program that has to work with one account and with several needs [FromProcess], [Detect], [LaunchEnv] and
// [ApplyEnv], and nothing else. The other operations are for tools that manage accounts.
//
// The library takes everything as explicit inputs ([Inputs]): the environment, the working
// directory, the home directory, the platform and a filesystem. It never reads process globals;
// [FromProcess] is the one convenience constructor that fills them from the running process.
//
// Part B blocks: B1 (env, credential locations), B2 (identity, usage and read-only
// credentials), B3 (live sessions), B4 (session handover), B5 (availability state), B6 (pools),
// B7 (active slot) and B8 (hops between accounts). The package does no network I/O, never
// rewrites credentials and never refreshes tokens.
package multiaccount

//go:generate cp ../spec/reserved.json reserved.json
//go:generate sh -c "python3 tools/gen_nfc.py > nfc_tables.go && gofmt -w nfc_tables.go"
