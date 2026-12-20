# Puppy Finds Home

An isometric pygame game for the Raspberry Pi 400: a little puppy crosses an endless-feeling,
wrapping garden to reach its cottage while dodging cats. No OpenGL: every character is a
pseudo-3D sprite ray-cast from simple shapes with numpy on first start, then cached.

## Install and play

    python3 -m pip install -r requirements.txt     # or: sudo apt install python3-pygame python3-numpy
    python3 puppy_home.py                          # F11 fullscreen, Esc quits from the title

The first start bakes about 1,600 sprites (about a minute on a Pi 400; cached in
`~/.cache/puppy-home/`). Made for a Raspberry Pi 400; runs anywhere with Python 3.9+, pygame 2 and numpy.

Controls: arrows/WASD move · Space bark (stuns nearby cats) · Shift/X jump · P pause · F3 debug

- The garden is a 168x168 torus (ground streamed in tiles): walk off any side and you come back on the other; the camera glides
  softly once the puppy leaves the middle of the screen. Only cats near the view are simulated.
- Electric fences (sparse, with frequent gates): touching the wire zaps puppy or cat flat for about
  a second. Both can jump over the wire; gates are free to pass but slow you down.
- Pigs nap, eat at troughs, then waddle over to the action and flop asleep again. They're solid,
  but jump onto one and you fly off three times as far (it wakes up, or falls asleep). Never land on
  an eating pig or in a trough: splash, game over (cats that do it are out for the round).
- Bump a sleeping cat and it wakes up groggy for a second; land on one and you bounce away
  boing-boing-boing, but it's furious for 6 s and sees three times as far.
- Each bone: +0.4 size and up to 2x speed, fading linearly over 20 s after the last one; a catch resets it.
  The home arrow only shows briefly after a bone, or now and then.
- You start at the spot farthest from home.
- Jumps are big (Shift). Running into a pig that isn't eating, or into a sleeping cat, launches you
  automatically (pig: 2 bounces, cat: 4); bounces keep going until you can land.
- Pigs get zapped by fences, back off a cell and fall asleep. Cats come in sizes: kittens see only
  close by and nap briefly, big toms see twice as far and sleep 3x longer. Cats that spot each
  other arch, hiss and stalk off.
- Sheep flocks (5-10) amble about. Bump or land on one: you pinball sheep to sheep (combo points)
  and get flung out past the flock, which scatters for a moment.
- Cats sense size: kittens run away from a puppy more than twice their size, and big cats
  watch a big puppy from much farther away.
- Hide in tall grass, grab bones (5+ for a star), don't get caught (another star). 3 stars = +1 heart.

## Tests and tools

All run headless (no window):

    python3 tests/test_mechanics.py      # 40 scripted checks of jumps, zaps, pigs, cats, sheep...
    python3 tests/test_levels.py         # level generation fuzz: every garden is playable
    python3 tests/test_soak.py           # autopilot plays many seeds/levels, checks invariants and all screens
    python3 tools/bench.py --sections    # frame-time benchmark per level, per draw section
    python3 tools/drive.py shots OUT     # contact sheets of the game; also play|keys|balance

`tools/preview_*.py OUT.png` render model sheets (need Pillow).

## Layout

- `puppy_home.py`: entry point. `pup/game.py`: game states, update and drawing.
- `pup/world.py`: level generation on a wrapping grid. `pup/ground.py`: ground streamed in tiles.
- `pup/actors.py`: puppy, cats, pigs, sheep. `pup/autopilot.py`: demo / test driver.
- `pup/models.py`, `pup/render3d.py`, `pup/bake.py`: the sprite painter and its cache.


## License

MIT, see `LICENSE`.
