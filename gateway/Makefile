CFLAGS ?= -O2 -g
CFLAGS += -std=c11 -Wall -Wextra -Wpedantic -Werror
.PHONY: test demo clean dashboard
gateway: main.c storage.h
	$(CC) $(CFLAGS) $< -o $@ -lsqlite3
test: gateway
	python3 -m unittest -v test test_discovery test_sync test_control
demo: gateway
	python3 nodes.py --demo
dashboard: gateway
	python3 server.py --demo
clean:
	rm -f gateway
