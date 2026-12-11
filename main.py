import argparse
import sys

from uemodel import NAME, VERSION
from uemodel.app.api import Api
from uemodel.app.container import Core
from uemodel.paths import UI


def run_window(core, debug):
    import webview

    api = Api(core)
    window = webview.create_window(
        f"{NAME} {VERSION}",
        url=str(UI / "index.html"),
        js_api=api,
        width=1500,
        height=860,
        min_size=(1150, 700),
        background_color="#050508",
    )
    api.bind(window)
    webview.start(debug=debug)


def main():
    parser = argparse.ArgumentParser(prog=NAME)
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--selftest", action="store_true")
    options = parser.parse_args()

    core = Core()
    if options.selftest:
        print(f"{NAME} {VERSION} ok")
        return 0
    try:
        run_window(core, options.debug)
    finally:
        core.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
