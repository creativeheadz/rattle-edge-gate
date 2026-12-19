# Edge gate

Small programs written in [Rattle](https://github.com/anthropics/rattle), each with a short statement
of what it does and a proof that it does that. Two decide which HTTP requests may pass an edge, by
one rule that both follow. A third, the [masker](#the-masker), hides long words in text.

- **`proxy`** is a reverse proxy. It listens, reads each request, and passes on to the application
  only what the rule admits. Everything else gets `403`. It can also hold each client to a pace, and
  answer `429` to a request that comes too soon.
- **`gate`** is the same decision as a question and an answer. nginx asks it about each request
  through `auth_request`, and does the passing on itself. It is slower to ask and has the stronger
  proof.
- **`rule`** is the library that both use: which requests are admitted, stated in mathematics, and
  the code that is proved to do exactly that.
- **`limit`** is the library for the pace: how often a client is admitted, a theorem about what
  that comes to, and the code that is proved to keep it.

It is a proof of concept, and so is Rattle: a research preview that its authors say should not guard
anything real yet. What it shows is the shape of the idea. The part of an edge that reads bytes
chosen by a stranger is a few hundred lines, and what those lines do for every possible input is
stated in a few short files and checked by a machine.

## Status

2026-12-19. Everything below is done and was run on one machine, against Rattle at commit
`3237c14` of 2026-12-17.

- **The proofs check.** `bazel build //gate //proxy //mask` succeeds, and a build of a proved crate
  fails unless every proof checks. It printed no axiom, so the proofs assume nothing beyond Rattle's
  own logic.
- **The specs and the theorems about them are checked a second way,** by the proof checker alone,
  with no compiler. `tools/check-theory.sh 1000` passes: 6,507 declarations with none refused, of
  which 6,000 are the Python oracle's answers on cases made at random.
- **The rule reads UTF-8 as Python does.** 1,000 of those cases are paths in code near the edges of
  what UTF-8 allows. The oracle asks Python's own strict decoder about each, and the rule agrees on
  all of them. A longer run of 3,000 agreed too.
- **The proved programs do what the specs say, on every case tried.** Against the Python oracle: the
  gate on 19,951 requests, the masker on 20,000 texts and the proxy on 8,000 requests, with no
  difference. For each request that the gate admitted, Python's own decoder read the same path as
  the rule's pieces say. The demos pass behind a real nginx.
- **The pace holds on the real clock.** `tools/pace-proxy.py` passes. In a flood of 55,043 requests
  over four seconds, at one request each 100 ms and ten at once, 50 passed. The theorem allows 50.
- **The proxy holds up.** It served 12,800 requests from 64 clients at once with none wrong, passed a
  256 MiB upload on whole, passed a slow answer on a piece at a time, and held 3 MiB at most.
- **The proofs notice a bug.** `tools/plant-bugs.py` puts 31 bugs into the source, one at a time: a
  slash in two bytes taken for a letter, a code that may say a dot, a read past the end of a text, a
  chunked body passed on, a pace that forgets what a client has used, a gate that says yes without
  asking. All 31 were refused.

In numbers: 1,335 lines of Rattle, 703 lines of specs that a reader has to trust, and about 2,700
lines of proof that nobody has to read.

| | Took |
|---|---|
| Building the Rattle compiler from source, once | 3 hours 5 minutes |
| The first proved build, which also checks Rattle's own library | 3 minutes 22 seconds |
| A proved build after changes to `rule`, `limit` and `proxy` | 10 seconds |
| Rechecking one crate's proofs while editing (`tools/dev.sh rule`) | 1 to 7 seconds |

## What gets through

The rules are arguments. A rule is the start of a request line.

```
proxy 127.0.0.1:8080 127.0.0.1:5000 'GET /health ' 'POST /api/v2/agent/'
```

A request is admitted when both of these hold:

1. Its first line is well formed: a method in capital letters, a space, a target, a space, `HTTP/1.0`
   or `HTTP/1.1`, and a carriage return and line feed. The target is a path, and may go on with a `?`
   and a query. The path starts with `/` and is as the next part says. The query holds only bytes
   that print.
2. That line starts with one of the rules.

So `GET /health ` with its closing space admits `/health` and nothing longer, while
`POST /api/v2/agent/` admits every clean path under that folder, with any query.

**A path.** A path writes letters, digits and `- . / _ ~` as they are. Any other byte is in code: a
`%` and two hex digits, such as `%20` for a space. A code may say a space or a byte that prints. It
may not say `.`, `/`, `\` or `%`. What the path says has no `..` and no `//`.

| Path | | Why |
|---|---|---|
| `/api/v2/agent/my%20file` | admitted | a space in code |
| `/api/v2/agent/caf%C3%A9` | admitted | a letter outside ASCII, as UTF-8 writes it |
| `/api/v2/agent/../admin` | refused | climbs out of its folder |
| `/api/v2/agent/%2e%2e/admin` | refused | a code may not say a dot |
| `/api/v2/agent/a%2Fb` | refused | a slash in code, which one application reads as a slash and another doesn't |
| `/api/v2/agent/%252e%252e/admin` | refused | a `%` in code, which would be a code again if it were read twice |
| `/api/v2/agent/..%C0%AF..%C0%AFadmin` | refused | a slash written in two bytes, which UTF-8 doesn't allow and a loose reader takes |
| `/api/v2/agent/100%` | refused | a `%` with no two hex digits |

A code may also say a byte past `~`, as part of a letter outside ASCII. Those bytes have to be
UTF-8, with each letter written in the one way that UTF-8 allows. A letter that is cut short, one
written in more bytes than it needs, half of a UTF-16 pair, and a number past the last letter are
all refused.

A rule is matched against the line as it is written. So the part of a path that a rule names can't
be in code: with the rule `GET /health `, the request `GET /%68ealth` is refused.

**The headers.** The proxy asks one thing more, because it has to know where a request ends. Each
header has to be a plain `Name: value` line. A `Transfer-Encoding` header is refused, and so is a
second `Content-Length`. The body is then as long as `Content-Length` says, or empty. A request
whose end could be read in two ways is how a second, unchecked request gets smuggled past a proxy,
so here it has only one reading.

Everything else gets `403`: an odd method, a second space, a tab, a host in the target, a zero byte, a
folded header, a body in chunks, a line that never ends, an empty request. With no rules, nothing
passes.

**The pace.** With `--pace`, the proxy also counts.

```
proxy --pace 120 20 --client x-real-ip 127.0.0.1:8080 127.0.0.1:5000 'POST /api/v2/agent/'
```

Each client may then have 120 admitted requests a minute, and 20 at once after a pause. A request
that comes too soon gets `429`, with a `Retry-After`. Only requests that the rule admits are
counted, so what the pace bounds is what reaches the application.

A client is the address that connects. Behind nginx that is always nginx, so `--client x-real-ip`
takes the client from that header's value, which nginx has to set. For an IPv6 address, the client
is its first eight bytes, which is one network.

The pace keeps one number for each client: the time when its next request is due. A request is
admitted if the one after it would then be due no more than twenty intervals from now.
[`limit/specs/Pace.antt`](limit/specs/Pace.antt) is all of it, in 86 lines.

## What is proved

Each layer is checked by AnTT, the proof checker that comes with Rattle.

**The rule.** [`rule/specs/Request.antt`](rule/specs/Request.antt) is the whole rule for a request
line, as a function that runs. [`rule/specs/Shape.antt`](rule/specs/Shape.antt) says the same thing
as a list of facts, the record `Admitted`, which is the easier one to read and to argue with. There a
path is a list of pieces, each a byte as it is or a code, and the facts are about what the pieces
say. Two theorems tie the files together:

- `admitted`, in [`rule/specs/Lemmas/Sound.antt`](rule/specs/Lemmas/Sound.antt): every request that
  the rule admits is as `Admitted` says. In particular what its path says has no `..`.
- `admits_it`, in [`rule/specs/Lemmas/Complete.antt`](rule/specs/Lemmas/Complete.antt): the rule
  admits every request that is as `Admitted` says. So the rule is no stricter than it reads, and it
  isn't empty.

**What an application reads.** The rule looks at a path once. An application behind it reads the
same bytes with a decoder of its own. [`rule/specs/Lemmas/Codes.antt`](rule/specs/Lemmas/Codes.antt)
proves what a decoder finds in an admitted path:

- `reads`: it reads exactly the bytes that the pieces say.
- `reads_no_dots` and `reads_no_slashes`: so it reads no `..` and no `//`.
- `reads_twice`: an application that reads the codes twice reads the same path. Nothing is in code
  twice.
- `reads_letters`: what it reads is UTF-8.
- `reads_rule`: a rule with no `%` in it is also the start of the line as the application reads it.
  So no code gets a request past a rule that its plain form wouldn't pass.

A code never says `.` or `/`, so the folders that an application finds are the ones that the path
writes as they are, whether it reads the codes or not.

[`rule/specs/Head.antt`](rule/specs/Head.antt) is the proxy's reading of the headers.

**The code is the rule.** Each function in [`rule/src/lib.rt`](rule/src/lib.rt) has a contract that
it returns what its namesake in the rule does, and the crate is `#![total]`: for any bytes at all
each function ends, never panics, and never reads outside its input. Nothing checks an index or a sum
as the program runs, because each is proved to be in range.

**The gate does nothing else.** `main`'s contract, in [`gate/src/main.rt`](gate/src/main.rt), is
about its system calls. In plain words, from `gating_plainly` in
[`gate/proofs/Calls.antt`](gate/proofs/Calls.antt): every call that the program's code makes is a
read of its input or a write of its output, and the bytes written so far are the start of the rule's
answer to the bytes read so far. So it opens no file and connects nowhere. `yes_means_admitted`, in
[`gate/proofs/Verdict.antt`](gate/proofs/Verdict.antt), puts the layers together in one line: if the
tenth byte that the gate has written is `2`, the `2` of `HTTP/1.1 204`, then what it has read is one
clean request line that starts with a rule.

**The pace is bounded.** [`limit/specs/Bound.antt`](limit/specs/Bound.antt) proves what the pace
comes to. With `interval` as the time between requests and `ahead` as how far ahead a client's next
request may come to be due:

- `never_more`: take any stretch of `span` milliseconds. However many requests a client sends in
  it, whenever in it they come, and whatever the client did before, the admitted ones number at most
  `(span + ahead) / interval`. With `--pace 120 20`, that is 20 at once and 2 more for each second.
- `never_more_at`: the same holds for each slot of the table that all clients share, whatever the
  others send. One client's requests never use up another slot's allowance.
- `on_time`: a request that comes when one is due is admitted. So the pace isn't empty.

Each function in [`limit/src/lib.rt`](limit/src/lib.rt) is proved to return what the pace says,
with no sum that can overflow. That includes `admit`, the one function that reads or changes the
table.

**The proxy has less proved of it,** and it is worth being exact about how much.

| | `gate` | `proxy` |
|---|---|---|
| The decision is the rule's, for every input | proved | proved, by the same code |
| No undefined behavior: no read or write outside a buffer, no use after free | proved | proved |
| It can't be made to panic | proved | proved of the rule's code and the pace's. The network code is in the Rust dialect, where a bad index would stop the program and not corrupt it |
| Nothing refused is passed on | proved of its system calls | by construction: `forward` is the only code that reaches the application, it has to be given a `Pass`, and only the rule's code can make one |
| A client is held to the pace | it keeps none | proved of the arithmetic and of the table. The clock's reading, the lock and the client's address come from code that isn't proved |
| It makes no other system call | proved | not proved |

The difference comes from one place. Rattle can state and prove what a program's system calls are,
and the gate has just two kinds, so its whole behavior fits in a theorem. The proxy uses Rattle's TCP
library, which has no such contracts yet. Proving the same of a server over raw system calls is
possible in Rattle, and is much more work than this.

## What is not proved

Rattle's own [threat model](https://github.com/anthropics/rattle/blob/main/rattle/docs/THREAT_MODEL.md)
is frank, and all of it applies here. The parts that matter most:

- **The step from source to MIR is trusted.** The proofs are about the compiler's intermediate form,
  and its authors say that the front end still miscompiles some programs. That is why
  `tools/compare.py` and `tools/compare-proxy.py` run the real programs against a second copy of the
  rule, written in Python.
- **The proof checker is new.** Nobody has read its kernel line by line.
- **The verdicts come from the compiler's own binary,** which no theorem covers. Rattle has a way to
  recheck a verdict with the proof checker alone (`bootstrap/recheck`). It wasn't run here.
- **The gate's claim about system calls leaves out the runtime's own:** for memory, for starting and
  for the final exit.
- **A proved program can still run out of stack or heap,** and then it aborts.
- **Nothing is said about time.** A sender that stalls holds a thread of the proxy, or one small
  process of the gate, until a timeout ends it.
- **What the proxy sends on is built by code with no contract yet.** `rule::outgoing` is proved to
  end and to stay inside its buffers, and the comparison checks its output byte for byte, but no
  theorem says what that output is.
- **The application has to read a request as the proxy does.** The proxy passes on only requests
  that have one reading, which is the most that it can do about that.
- **Letters that look like a slash or a dot are passed as the letters they are,** such as the
  full-width ones. An application that folds such letters into ASCII after it reads a path is on
  its own.
- **That the rule's UTF-8 is the standard's is tested and not proved.** The rule's reading is 50
  lines in `Request.antt`, and it agrees with Python's decoder on every case tried.
- **The pace's theorem is about the numbers that the proxy gives it.** The proxy reads the clock,
  takes a lock and finds the client's address in code that is proved safe and nothing more.
  `tools/pace-proxy.py` tests those parts on the real clock.
- **Two clients can share a slot of the pace's table.** There are 65,521 slots. Clients that share
  one share its allowance, so each gets no more than the pace says and may get less. Someone who
  can choose their address could aim for another client's slot.
- **The header that names a client is taken on trust.** With `--client`, the proxy has to listen
  where only nginx can reach it.

## The masker

`mask` is a filter for text that may hold a secret, such as the output of a command that you are
about to paste somewhere, or to let a model read.

```
some-command | mask 15
```

A word is a run of bytes with no space, tab or line end in it. A word of more bytes than the limit
comes out as that many stars. Every other byte comes out as it went in.

```
The password for user admin is Xk9#mQ2$vL7@pR4!wZ8     becomes
The password for user admin is *******************
```

It goes by length alone, and never by what a word says or what stands near it. A redaction by pattern
fails open: the day a tool words its output another way, the pattern matches nothing and the secret
goes through. This one fails closed. Ordinary long words go to stars too, such as a long path or a
full timestamp, which is the price.

What is proved, from `never_shown` in [`mask/proofs/Verdict.antt`](mask/proofs/Verdict.antt): take
any string that has no gap in it and is longer than the limit. If it can be read anywhere in what the
program has written, it is nothing but stars. That holds after every system call of every run.
The program also only reads its input and writes its output, as the gate does.

What it can't hide: a secret that is no longer than the limit, and one with spaces in it, which
shows a word at a time. With no limit, or one that isn't a number, it hides every word.
[`mask/specs/Mask.antt`](mask/specs/Mask.antt) is all of what it does, in 70 lines.

## Trying it

Rattle has to be next to this folder, under the name `upstream`:

```sh
git clone https://github.com/anthropics/rattle upstream
git clone https://github.com/creativeheadz/rattle-edge-gate edge-gate
```

`tools/check-theory.sh` then checks the rule, the pace and every theorem about them from nothing,
in a few seconds. It needs only `antt`, which the first ten minutes of Rattle's bootstrap build.

The programs need the Rattle compiler. Building that took three hours here, once. After that a
build of these crates takes seconds.

```sh
(cd upstream/rattle && ./bootstrap.sh)      # once
cd edge-gate
bazel build //gate //proxy //mask           # proves the programs, then compiles them
bazel-bin/proxy/proxy 127.0.0.1:8080 127.0.0.1:5000 'GET /health ' 'POST /api/v2/agent/'
```

The build fails unless every proof checks. While editing, `tools/dev.sh rule` rechecks only what
changed and prints each goal that is still open.

| Command | What it does |
|---|---|
| `tools/check-theory.sh` | Checks the rule, the pace, their theorems, and the oracle's answers on cases made at random |
| `tools/plant-bugs.py` | Puts 31 bugs into the source, one at a time, and checks that the proofs refuse each |
| `tools/compare.py bazel-bin/gate/gate 5000` | Runs the gate and the Python oracle on 5,000 random requests and reports any difference |
| `tools/compare.py --mask bazel-bin/mask/mask 2000` | The same for the masker, on 2,000 random texts |
| `tools/compare-proxy.py bazel-bin/proxy/proxy 2000` | Sends 2,000 requests through the proxy to an application that echoes them, and compares what arrived with what should have |
| `tools/pace-proxy.py bazel-bin/proxy/proxy` | Checks the pace on the real clock: bursts, waits, clients by address and by header, and a flood against the theorem |
| `tools/stress-proxy.py bazel-bin/proxy/proxy` | Loads the proxy: 64 clients at once, a 256 MiB upload, and an answer that comes in pieces |
| `demo/proxy.sh` | Runs the proxy in front of a stand-in application, alone and behind a real nginx (in Docker) |
| `demo/gate.sh` | Puts the gate behind a real nginx and asks it fifteen things |
| `demo/systemd-check.sh` | Starts the gate from `deploy/`'s units with your own systemd, and removes them again |

## Putting it at an edge

Neither program speaks TLS, so nginx or another proxy still ends that.

**The proxy** takes the application's place behind nginx, and has the application as its own
upstream. [`deploy/edge-proxy.service`](deploy/edge-proxy.service) runs it, and
[`deploy/nginx-edge-proxy.conf`](deploy/nginx-edge-proxy.conf) says what to change in nginx. It
serves one request for each connection, which is what nginx asks of an upstream by default, and one
thread for each connection, up to 256 at once. It doesn't pass on WebSockets or bodies in chunks.
Answers that stream, and uploads of any size with a `Content-Length`, go through. For a pace by
client, nginx sets `X-Real-IP` and the proxy is started with `--client x-real-ip`. The table of the
pace takes half a megabyte, whatever the number of clients.

**The gate** is started by systemd for each connection, with the connection as its input and output,
so it needs no code for sockets at all. [`deploy/edge-gate.socket`](deploy/edge-gate.socket) and
[`deploy/edge-gate@.service`](deploy/edge-gate@.service) do that, and
[`deploy/nginx-edge-gate.conf`](deploy/nginx-edge-gate.conf) has nginx ask it before passing a
request on. One process for each request is slow next to the proxy. For traffic like agents
checking in, it is fine.

## Layout

| Path | Contents |
|---|---|
| `rule/` | The library. `specs/` is what it promises, `src/lib.rt` the code, `proofs/` the proofs that nobody has to read |
| `limit/` | The pace: `specs/Pace.antt` is the rule, `specs/Bound.antt` the theorem, `src/lib.rt` the code |
| `gate/` | The run-once program, its claim about system calls, and that claim's proof |
| `proxy/` | The long-running program |
| `mask/` | The masker, with what it does, its claim and their proofs |
| `theory/` | A stand-in project that lets `antt` check the specs and most proofs without the compiler |
| `tools/` | The Python oracle, the comparisons, and the generators of the checked examples |
| `deploy/`, `demo/` | Units and config for a real edge, and scripts that try them |
| `compilers/` | A way to use a compiler from a middle stage of the bootstrap |

## License

Apache License 2.0, the same as Rattle's. See [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).
