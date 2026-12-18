"""Direct-answer screening, using the full E condition from the paired trial."""

from . import trial17


def main():
    trial17.main(direct=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from None
