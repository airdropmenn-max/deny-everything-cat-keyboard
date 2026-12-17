# Deny Everything: The Cat on the Keyboard

![make.fun bounty](https://make.fun/badge/u-jackxyz72-deny-everything-the-cat-on-the-keyboard-ffa826e7.svg)
![rank](https://make.fun/badge/u-jackxyz72-deny-everything-the-cat-on-the-keyboard-ffa826e7/airdropmenn-max/deny-everything-cat-keyboard/rank.svg)
![reward](https://make.fun/badge/u-jackxyz72-deny-everything-the-cat-on-the-keyboard-ffa826e7/airdropmenn-max/deny-everything-cat-keyboard/reward.svg)

Entry for the make.fun bounty
[Deny Everything: The Cat on the Keyboard](https://make.fun/bounty/u-jackxyz72-deny-everything-the-cat-on-the-keyboard-ffa826e7).

An orange tabby sits squarely on a foreground keyboard, caught mid-crime:
one paw raised in a palm-out "not me" wave (sticky note on the monitor
agrees), the other paw still planted on the glowing keys with letters
bursting off them. Its eyes slide sideways toward the screen, where
`asdfghjkl;;;` / `qwertyuiop!!` / `zxcvbnm,,,` glow huge — and the red
**SENT ✓✓** pill proves the gibberish already went out. Sweat drops, a
folded ear, a tipped coffee mug and an escaped mouse complete the evidence.

## How it works

`main.py` is a deterministic, standard-library-only renderer (no Pillow,
no fonts, no assets). It paints the scene with scanline spans on a 2×
supersampled canvas — ellipses, polygons, capsules, a small hand-defined
stroke font for the lettering — box-downsamples to 1024×1024 with a soft
vignette and a whisper of dither, and writes the PNG by hand with
`zlib`/`struct`.

It writes `entry.png` (1024×1024, under 1 MiB) to `$MAKEFUN_OUTPUT_DIR`
when set, otherwise to `/output`, creating the directory if needed and
never deleting it. Every run produces byte-identical output.

## Run

```sh
python3 main.py            # writes /output/entry.png
MAKEFUN_OUTPUT_DIR=. python3 main.py
```

## License

MIT
