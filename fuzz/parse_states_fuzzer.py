import sys

import atheris

with atheris.instrument_imports():
    from tool.states import StateError, parse_states


def TestOneInput(data):
    text = data.decode("utf-8", errors="replace")
    try:
        parse_states(text)
    except StateError:
        pass


def main():
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
