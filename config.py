"""App configuration.

Put API keys here (never commit real keys). You can also use the matching
environment variable or a line in `.env`; this file takes priority.

- GROQ_API_KEY: existing Groq chat tab.
- NVIDIA_API_KEY: NVIDIA NIM free chat board in Script Details.
"""


NVIDIA_API_KEY = ""


BODY_PARTS = [
  "head",
  "body",
  "hand_left_upper",
  "hand_left_lower",
  "hand_right_upper",
  "hand_right_lower",
  "leg_left_upper",
  "leg_left_lower",
  "leg_right_upper",
  "leg_right_lower",
  "lip_happy",
  "lip_idle",
  "lip_scared",
  "lip_angry",
  "lip_shocked",
  "hand_left_open",
  "hand_right_open",
  "hand_left_close",
  "hand_right_close",
  "hand_left_point",
  "hand_right_point",
]