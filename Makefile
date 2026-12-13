# BEGIN OPTIONAL ELIA98 MAKE TARGET
.PHONY: remove-elia98

# Explicitly remove the optional ELIA 98 module without touching ELIA QUANT data.
remove-elia98:
	python scripts/remove_elia98.py --confirm
# END OPTIONAL ELIA98 MAKE TARGET
