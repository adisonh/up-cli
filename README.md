# up

Start any project with one command.

```sh
up                 # the project you're in
up my-shop         # one beside this folder, or beside any folder above it
up --only web,api  # some of its programs
up --list          # what would start, without starting it
```

`up` works out how a project starts, runs each part side by side with a colored label, restarts what crashes, says who holds a port you need, and keeps it all running in the background until you say `up stop`.

## Install

```sh
curl -fsSL https://raw.githubusercontent.com/adisonh/up-cli/main/install.sh | sh
```

For Apple Silicon Macs with macOS 15 or newer, and for Linux. Intel Macs don't work yet. It downloads one program to `~/.local/bin`, checks it, and says what to do if that folder isn't on your PATH. Run it again to update. To uninstall, run `up stop --all`, then delete `~/.local/bin/up` and `~/.local/state/up`.

### Windows

`up` runs in [WSL 2](https://learn.microsoft.com/windows/wsl/install), which is Linux inside Windows. If you don't have it, open PowerShell as administrator, run this and restart:

```powershell
wsl --install
```

Then open Ubuntu from the Start menu and run the install line above there. Use `up` from Ubuntu too. Projects on your Windows drive are under `/mnt/c`, and their pages open in your normal browser. The tools a project needs, such as Node, have to be installed in Ubuntu.

## The first run

`up` runs whatever a project tells it to, so the first time it shows the commands and asks whether you trust them. It asks again if they change. It compares the commands and npm scripts it shows, not every file they use.

Then it offers to:

- create a missing `.env` from `.env.example`, with stand-ins like `your-key-here` left empty for you to fill in. It never changes a `.env` you already have.
- install missing npm, pnpm, yarn, bun or Composer packages.
- make a Python environment in `.venv` and install the project's packages into it, unless one is already active.
- download Git submodules that `git clone` left empty.
- get pnpm or Yarn through Node's Corepack, kept in `up`'s own folder. For other missing tools, such as Go, it says how to install them.
- start the project's databases, when it lists them in a Docker Compose file. See below.

`--yes` answers yes to all of it, and `--ask` asks again about `.env` files and databases. Scripts and CI need it for projects you haven't approved. Your answers are kept in `~/.local/state/up`.

## Databases

If a Compose file such as `docker-compose.dev.yml` or `compose.yml` holds databases, or helpers like Redis and Mailpit, `up` offers to start just those, waits until they answer, then starts the project. If Docker Desktop isn't open, it offers to open it.

- It stops the ones it started when you run `up stop`. It never removes a container or its data.
- One that is already running, or whose port something else is using, is left alone.
- It skips optional services (`profiles`), ones the project builds itself, and ones with no port open to your computer.
- When a file lists several kinds, such as both MySQL and Postgres, it can't tell which you want and starts none.
- It doesn't create tables. Run the project's own migration command for that.

## Leaving and stopping

Ctrl-C, `q` and closing the terminal only leave the view. The project keeps running.

| Command | What it does |
|---|---|
| `up` | Start the project, or go back to its output if it's running |
| `up stop` | Stop the project you're in, and the databases `up` started for it |
| `up stop NAME` | Stop a project from anywhere |
| `up stop --all` | Stop everything |
| `up ps` | List what's running, with addresses |

In scripts and CI, where nobody is watching, `up` stays in the foreground and Ctrl-C stops it. `up -f` does the same in a terminal.

## Keys

| Key | |
|---|---|
| `r` | Restart what's on screen |
| `o` | Open the project in your browser |
| `1`-`9` | Show one program. The others keep running, and a crash still shows |
| `0` | Show them all, with the latest of what you missed |
| `h` | List the keys |
| `q` or Ctrl-C | Leave it running and get your terminal back |

## What it recognizes

The first match wins:

1. `up.toml`
2. `Procfile.dev`, `bin/dev`
3. A server and a website, together when a project has both:
   - Django, Flask, FastAPI, Starlette, Litestar, Quart, Sanic, Streamlit, Gradio, Laravel, Symfony and other PHP sites, Rails, Rack, Jekyll, Phoenix, Spring Boot, Quarkus, .NET, Rust and Go
   - `package.json`: `dev`, else `start` or `serve`, using npm, pnpm, yarn or bun. A `dev` that uses `concurrently` or `run-p` is split into its parts. Names like `frontend:dev` run beside it, but not jobs like `db:migrate:dev`.
4. `Procfile`, Blood, Swift, `make dev`, `just dev`, Docker Compose
5. A language's own build file, when it describes a program and not a library. See below.
6. The same checks one folder down, so `frontend/` and `backend/` start together
7. A lone `index.html`, served on port 8000
8. `make run`, `just run` or a Taskfile, also with `serve` or `start` as the name
9. A single source file, such as `main.py`, `Main.java` or `main.c`

It guesses. On 67 well-known open-source projects it hadn't been tuned for, it was right a bit more than half the time, so check `up --list` first.

### Languages

| | Languages |
|---|---|
| Build file or source file | C, C++, Clojure, Crystal, Dart, .NET (C#, F#), Elixir, Go, Haskell, Java, JavaScript, Kotlin, Nim, OCaml, Scala, Swift, TypeScript, V, Zig |
| Build file only | Ada, Blood, D, Elm, Flutter, Fortran, Gleam, Rust, Visual Basic |
| Source file only | Bash, Groovy, Janet, Julia, Lua, Odin, Perl, PHP, Prolog, Python, R, Racket, Raku, Ruby, Tcl |

A source file counts when it has a usual name, such as `main`, `app` or `server`. JavaScript and TypeScript files must also start a server, because many `index.js` files are libraries. For anything else, write an `up.toml`.

## When it guesses wrong

`up --init` writes its guess to `up.toml` for you to edit:

```toml
[services.api]
run = "npm run dev"
dir = "server"    # optional, relative to this file
port = 4000       # optional, checked before starting
restart = false   # optional, defaults to true
```

## Good to know

- A crash restarts after 1, 2, 4, 8, then 16 seconds. If it crashes quickly again after that, `up` gives up on it. It doesn't retry a taken port or a missing command.
- Programs get 5 seconds to stop. A second `up stop` kills them at once.
- Programs can't read what you type, so their own keys, like Vite's `h`, don't work, and neither do programs that ask questions. Ctrl-Z is off while `up` runs.
- Naming who holds a port needs `lsof`, which macOS includes.
- Recent output is kept in `~/.local/state/up`, readable only by you, up to about 8 MB per project.
- Projects don't start again by themselves after a restart of the computer.

## Develop

Needs [Blood](https://github.com/anomalyco/blood) 0.0.22.

```sh
blood pkg fetch    # once
blood check && blood test
blood build -o ./up --opt s --lto full && tests/e2e.sh && python3 tests/terminal.py && tests/install.sh
```

| Folder | What's in it |
|---|---|
| `src` | The command itself, its options and its output |
| `src/detect` | Works out how a project starts: `frameworks.blood` for servers, `languages.blood` for plain programs |
| `src/setup` | Trust, `.env` files, installs, tools and databases |
| `src/run` | Runs programs in the background, shows them and stops them |
| `tests` | Unit tests (`*_tests.blood`), and tests that run the built `up` |

## License

[MIT](LICENSE)
