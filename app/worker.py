"""RoboDojo's foreground and standby workers each own a Kit context."""

from bootstrap import run, say


def main(app):
    from simulation import Session

    say('{"type":"warm"}')
    Session(app).loop()


if __name__ == "__main__":
    run(main)
