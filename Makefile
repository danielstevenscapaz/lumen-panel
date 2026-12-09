PREFIX   ?= $(HOME)/.local
BINDIR   ?= $(PREFIX)/bin
DATADIR  ?= $(PREFIX)/share
APPDIR   ?= $(DATADIR)/applications
PKGDIR   ?= $(DATADIR)/lumen-panel

.PHONY: install uninstall probe mock test test-hw hook

# Install the theme-follow hook. If a hook from an earlier version is already
# present (possibly called from post-boot.d), update it in place so existing
# callers keep working; otherwise use omarchy hook install.
hook:
	@if [ -f "$(HOME)/.config/omarchy/hooks/theme-set.d/20-razer-theme-sync" ]; then \
		install -m 755 bin/lumen-panel-theme-hook.sh \
			"$(HOME)/.config/omarchy/hooks/theme-set.d/20-razer-theme-sync"; \
	else \
		omarchy hook install theme-set bin/lumen-panel-theme-hook.sh; \
	fi

install:
	install -d "$(BINDIR)" "$(APPDIR)" "$(PKGDIR)"
	rm -rf "$(PKGDIR)/lumen_panel"
	cp -R lumen_panel "$(PKGDIR)/lumen_panel"
	sed "s|@PKGDIR@|$(PKGDIR)|g" bin/lumen-panel.in > "$(BINDIR)/lumen-panel"
	chmod 755 "$(BINDIR)/lumen-panel"
	sed "s|@BINDIR@|$(BINDIR)|g" data/lumen-panel.desktop.in > "$(APPDIR)/lumen-panel.desktop"

uninstall:
	rm -f "$(BINDIR)/lumen-panel" "$(APPDIR)/lumen-panel.desktop"
	rm -rf "$(PKGDIR)"

probe:
	python -m lumen_panel --probe

mock:
	python -m lumen_panel --mock

test:
	python -m unittest discover -s tests -p 'test_*.py' -v

test-hw:
	python tests/drive.py
