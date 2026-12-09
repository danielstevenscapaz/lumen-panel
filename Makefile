PREFIX   ?= $(HOME)/.local
BINDIR   ?= $(PREFIX)/bin
DATADIR  ?= $(PREFIX)/share
APPDIR   ?= $(DATADIR)/applications
PKGDIR   ?= $(DATADIR)/lumen-panel
ICONDIR  ?= $(DATADIR)/icons/hicolor/scalable/apps
APP_ID   ?= io.github.danielstevenscapaz.LumenPanel

.PHONY: install uninstall probe mock test test-hw hook

# Install the theme-follow hook for theme changes and for login. The same
# script works in either hook directory: it reads the current theme itself and
# waits for the daemon, so it needs no arguments.
hook:
	omarchy hook install theme-set bin/lumen-panel-theme-hook.sh
	omarchy hook install post-boot bin/lumen-panel-theme-hook.sh

install:
	install -d "$(BINDIR)" "$(APPDIR)" "$(PKGDIR)" "$(ICONDIR)"
	rm -rf "$(PKGDIR)/lumen_panel"
	cp -R lumen_panel "$(PKGDIR)/lumen_panel"
	sed "s|@PKGDIR@|$(PKGDIR)|g" bin/lumen-panel.in > "$(BINDIR)/lumen-panel"
	chmod 755 "$(BINDIR)/lumen-panel"
	sed "s|@BINDIR@|$(BINDIR)|g" data/lumen-panel.desktop.in > "$(APPDIR)/lumen-panel.desktop"
	install -m 644 "data/icons/hicolor/scalable/apps/$(APP_ID).svg" "$(ICONDIR)/$(APP_ID).svg"
	-gtk4-update-icon-cache -f -t "$(DATADIR)/icons/hicolor" 2>/dev/null || true
	-update-desktop-database "$(APPDIR)" 2>/dev/null || true

uninstall:
	rm -f "$(BINDIR)/lumen-panel" "$(APPDIR)/lumen-panel.desktop"
	rm -f "$(ICONDIR)/$(APP_ID).svg"
	rm -rf "$(PKGDIR)"
	-gtk4-update-icon-cache -f -t "$(DATADIR)/icons/hicolor" 2>/dev/null || true

probe:
	python -m lumen_panel --probe

mock:
	python -m lumen_panel --mock

test:
	python -m unittest discover -s tests -p 'test_*.py' -v

test-hw:
	python tests/drive.py
