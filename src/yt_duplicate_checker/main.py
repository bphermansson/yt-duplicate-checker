import sys
from yt_duplicate_checker.gui import DuplicateCheckerApp

def main():
    app = DuplicateCheckerApp()
    return app.run(sys.argv)

if __name__ == "__main__":
    sys.exit(main())
