"""Layout, tuning and palette constants."""
CELL = 40
COLS, ROWS = 20, 14
HUD = 40
W = COLS * CELL
PH = ROWS * CELL          # play-field height
H = HUD + PH
FPS = 60
SS = 3                    # supersampling factor for baked sprites
START_CELL = (1, 1)

# Puppy
PUPPY_SPEED = 172
PUPPY_ACCEL = 1500
PUPPY_FRICTION = 1300
PUPPY_SIZE = 24           # collision box
START_LIVES = 3
MAX_LIVES = 5
INVULN_TIME = 2.5
BARK_RADIUS = 120
BARK_NOISE_RADIUS = 250
BARK_COOLDOWN = 5.0
STUN_TIME = 2.2
CATCH_DIST = 22
BONES_PER_LEVEL = 5

# Time of day phases, cycled per level.
# grade: multiplier baked into background; atmo: (rgb, alpha) overlay or None
# light: radius of the puppy's light at night; shadow: offset of cast shadows
PHASES = [
    dict(name="Morning", grade=(1.0, 1.02, 0.98), atmo=None, light=0,
         shadow=(5, 3), icon="sun", sky_top=(118, 178, 236), sky_bot=(214, 236, 250)),
    dict(name="Noon", grade=(1.05, 1.05, 1.0), atmo=None, light=0,
         shadow=(1, 2), icon="sun", sky_top=(90, 160, 240), sky_bot=(200, 230, 255)),
    dict(name="Golden Hour", grade=(1.2, 0.93, 0.68), atmo=None, light=0,
         shadow=(-7, 3), icon="sunset", sky_top=(120, 110, 190), sky_bot=(255, 190, 130)),
    dict(name="Dusk", grade=(0.7, 0.58, 0.84), atmo=None, light=170,
         shadow=(-6, 2), icon="moon", sky_top=(50, 40, 100), sky_bot=(200, 120, 150)),
    dict(name="Night", grade=(0.36, 0.44, 0.72), atmo=None, light=150,
         shadow=(0, 2), icon="moon", sky_top=(10, 14, 40), sky_bot=(40, 50, 100)),
]

# Palette
WHITE = (255, 255, 255)
BLACK = (18, 16, 24)
INK = (40, 28, 30)               # sprite outline colour
YELLOW = (255, 214, 72)
RED = (226, 60, 64)
HUD_TOP = (52, 46, 74)
HUD_BOT = (34, 30, 50)
