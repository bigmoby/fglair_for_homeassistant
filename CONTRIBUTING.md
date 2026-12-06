# Contribution guidelines

Contributing to this project should be as easy and transparent as possible, whether it's:

- Reporting a bug
- Discussing the current state of the code
- Submitting a fix
- Proposing new features

## Github is used for everything

Github is used to host code, to track issues and feature requests, as well as accept pull requests.

Pull requests are the best way to propose changes to the codebase.

1. Fork the repo and create your branch from `main`.
2. If you've changed something, update the documentation.
3. Make sure your code lints (using `scripts/lint`).
4. Test you contribution.
5. Issue that pull request!

## Any contributions you make will be under the MIT Software License

In short, when you submit code changes, your submissions are understood to be under the same [MIT License](http://choosealicense.com/licenses/mit/) that covers the project. Feel free to contact the maintainers if that's a concern.

## Report bugs using Github's [issues](../../issues)

GitHub issues are used to track public bugs.
Report a bug by [opening a new issue](../../issues/new/choose); it's that easy!

## Write bug reports with detail, background, and sample code

**Great Bug Reports** tend to have:

- A quick summary and/or background
- Steps to reproduce
  - Be specific!
  - Give sample code if you can.
- What you expected would happen
- What actually happens
- Notes (possibly including why you think this might be happening, or stuff you tried that didn't work)

People *love* thorough bug reports. I'm not even kidding.

## Use a Consistent Coding Style

Use [Ruff](https://docs.astral.sh/ruff/) (`ruff check` and `ruff format`) to make sure the code follows the style.
Running `pre-commit run --all-files` applies every check used by the CI.

## Test your code modification

This custom component is based on [integration_blueprint template](https://github.com/ludeeus/integration_blueprint).

It comes with development environment in a container, easy to launch
if you use Visual Studio Code. With this container you will have a stand alone
Home Assistant instance running and already configured with the included
[`configuration.yaml`](./config/configuration.yaml)
file.

## Using AI tools

**Using AI assistants (Claude, Copilot, ChatGPT and others) is absolutely allowed.** Use them as much as you like.

It's only a matter of responsibility: **the author of a commit or a pull request is the only one responsible for it**, not the tool that helped write it. So:

1. **You must understand every line you send.** You should be able to answer questions about your change during the review.
2. **You must test it.** Run the checks and the tests (`make lint-ruff`, `make lint-mypy`, `make test`), and if possible try the change on your heat pump.
3. **No AI signatures in commits or pull requests.** Please remove lines like `Co-Authored-By: Claude ...`, links to AI sessions, or "Generated with ..." before you push. An AI can't be responsible for a change, so only the people who are should sign it.

Pull requests that look generated and never tested may be closed without a full review. Again, this is not about the tool: it's about who takes responsibility for the change.

## License

By contributing, you agree that your contributions will be licensed under its MIT License.
