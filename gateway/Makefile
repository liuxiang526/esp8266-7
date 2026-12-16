CFLAGS ?= -O2 -g
CFLAGS += -std=c11 -Wall -Wextra -Wpedantic -Werror
.PHONY: test demo clean
gateway: main.c
	$(CC) $(CFLAGS) $< -o $@
test: gateway
	python3 test.py
demo: gateway
	python3 nodes.py --demo
clean:
	rm -f gateway
