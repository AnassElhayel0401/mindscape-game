"""
Mindscape — A contemplative survival game.
Control a cloaked wanderer through a world that reflects your inner state.
Keep stress below 100 % for 60 seconds to restore harmony to the Mindscape.
"""

import pygame
import sys
import math
import random
import os
from collections import deque
import numpy as np

# ─────────────────────────────────────────────
#  CONSTANTS
# ─────────────────────────────────────────────
SCREEN_W, SCREEN_H = 960, 540
FPS            = 60
GAME_DURATION  = 45
MAX_STRESS     = 100.0

PLAYER_SPEED   = 5.5
PLAYER_ACCEL   = 0.4
PLAYER_FRICTION = 0.85
PLAYER_SIZE    = 80   # display size for player sprite

ENEMY_SIZE     = 90
ORB_SIZE       = 70

STRESS_HIT     = 22.0   # stress gained on enemy collision (slightly lower for fairness)
STRESS_ORB     = 18.0   # stress removed on orb collect
STRESS_PASSIVE_DECAY = 0.08   # per frame when moving calmly (faster recovery)
STRESS_ERRATIC_GAIN  = 0.15   # per frame when moving erratically (faster penalty)

CHALLENGE_INTERVAL_MIN = 6   # seconds between challenges (faster)
CHALLENGE_INTERVAL_MAX = 12

SHAKE_THRESHOLD = 75.0

STATE_MENU     = "menu"
STATE_PLAYING  = "playing"
STATE_WIN      = "win"
STATE_LOSE     = "lose"

# ─────────────────────────────────────────────
#  HELPERS
# ─────────────────────────────────────────────
HERE = os.path.dirname(os.path.abspath(__file__))

def load_img(filename, size=None, colorkey=None):
    path = os.path.join(HERE, filename)
    try:
        img = pygame.image.load(path).convert_alpha()
    except pygame.error:
        surf = pygame.Surface((size or (64, 64)), pygame.SRCALPHA)
        surf.fill((200, 200, 200, 180))
        return surf
    if colorkey is not None:
        img = img.convert()
        img.set_colorkey(colorkey)
    if size:
        img = pygame.transform.smoothscale(img, size)
    return img

def lerp(a, b, t):
    return a + (b - a) * t

def lerp_color(c1, c2, t):
    return tuple(int(lerp(c1[i], c2[i], t)) for i in range(3))

# ─────────────────────────────────────────────
#  PARTICLE
# ─────────────────────────────────────────────
class Particle:
    def __init__(self, x, y, calm):
        self.x = x + random.uniform(-20, 20)
        self.y = y + random.uniform(-20, 20)
        self.vx = random.uniform(-1.5, 1.5)
        self.vy = random.uniform(-2.5, -0.5)
        self.life = random.randint(30, 60)
        self.max_life = self.life
        self.calm = calm

    def update(self):
        self.x += self.vx
        self.y += self.vy
        self.vy += 0.04
        self.life -= 1

    def draw(self, surf):
        self.draw_at(surf, int(self.x), int(self.y))
    
    def draw_at(self, surf, x, y):
        t = self.life / self.max_life
        r = int(6 * t)
        if r < 1:
            return
        alpha = int(220 * t)
        col = (180, 230, 255, alpha) if self.calm else (180, 60, 80, alpha)
        s = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
        pygame.draw.circle(s, col, (r, r), r)
        surf.blit(s, (x - r, y - r))

# ─────────────────────────────────────────────
#  PLAYER
# ─────────────────────────────────────────────
class Player:
    def __init__(self, img_calm):
        self.x = SCREEN_W // 2
        self.y = SCREEN_H // 2
        self.vx = 0.0
        self.vy = 0.0
        self.img_calm = img_calm
        self.rect = pygame.Rect(0, 0, PLAYER_SIZE - 20, PLAYER_SIZE - 20)
        self.vel_history = deque(maxlen=20)
        self.erratic = 0.0   # 0..1
        self.facing_angle = 0.0
        self.breathing = False
        self.breath_timer = 0

    def update(self, keys, breathing=False):
        self.breathing = breathing
        # Physics-based movement with acceleration
        ax = ay = 0
        if keys[pygame.K_w] or keys[pygame.K_UP]:    ay -= 1
        if keys[pygame.K_s] or keys[pygame.K_DOWN]:  ay += 1
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:  ax -= 1
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]: ax += 1
        
        # Normalize diagonal
        if ax and ay:
            ax *= 0.707
            ay *= 0.707
        
        # Apply acceleration
        self.vx += ax * PLAYER_ACCEL
        self.vy += ay * PLAYER_ACCEL
        
        # Apply friction
        self.vx *= PLAYER_FRICTION
        self.vy *= PLAYER_FRICTION
        
        # Limit max speed (slower when breathing)
        max_spd = PLAYER_SPEED * (0.6 if breathing else 1.0)
        spd = math.hypot(self.vx, self.vy)
        if spd > max_spd:
            self.vx = self.vx / spd * max_spd
            self.vy = self.vy / spd * max_spd
        
        # Update position
        self.x = max(40, min(SCREEN_W - 40, self.x + self.vx))
        self.y = max(40, min(SCREEN_H - 40, self.y + self.vy))
        
        # Update facing angle based on velocity
        if spd > 0.5:
            target_angle = math.degrees(math.atan2(self.vy, self.vx)) + 90
            self.facing_angle = lerp(self.facing_angle, target_angle, 0.15)
        
        # Track erratic movement
        self.vel_history.append((self.vx, self.vy))
        reversals = 0
        hist = list(self.vel_history)
        for i in range(1, len(hist)):
            if hist[i][0] * hist[i-1][0] < 0 or hist[i][1] * hist[i-1][1] < 0:
                reversals += 1
        self.erratic = min(1.0, reversals / 8.0)
        self.rect.center = (int(self.x), int(self.y))

    def draw(self, surf, stress_pct, shake_x=0, shake_y=0):
        self.draw_at(surf, stress_pct, int(self.x) + shake_x, int(self.y) + shake_y)
    
    def draw_at(self, surf, stress_pct, x, y):
        t = stress_pct / 100.0
        # Start with clean copy
        img = self.img_calm.copy()
        
        # Apply breathing scale effect
        breath_scale = 1.0
        if self.breathing:
            breath_scale = 1.0 + 0.05 * math.sin(pygame.time.get_ticks() * 0.005)
        if breath_scale != 1.0:
            new_size = (int(PLAYER_SIZE * breath_scale), int(PLAYER_SIZE * breath_scale))
            img = pygame.transform.smoothscale(img, new_size)
        
        # tint toward purple/dark when stressed - only on visible pixels
        if t > 0.05:
            w, h = img.get_size()
            # Use pixelarray for faster pixel manipulation
            try:
                import numpy
                arr = pygame.surfarray.pixels4d(img)
                # Extract alpha channel
                alpha = arr[:, :, 3]
                # Create mask for visible pixels
                visible = alpha > 20
                # Apply tint only to visible pixels
                tint_factor = t * 0.5
                arr[visible, 0] = (arr[visible, 0] * 0.6).astype(numpy.uint8)  # R
                arr[visible, 1] = (arr[visible, 1] * 0.3).astype(numpy.uint8)  # G  
                arr[visible, 2] = numpy.clip(arr[visible, 2] + int(80 * t), 0, 255).astype(numpy.uint8)  # B
                del arr
            except:
                # Fallback: simple surface blit with chroma key simulation
                pass
        
        # rotation based on facing + stress wobble
        wobble = math.sin(pygame.time.get_ticks() * 0.01) * (t * 8)
        angle = self.facing_angle + wobble
        img = pygame.transform.rotate(img, angle)
        r = img.get_rect(center=(x, y))
        surf.blit(img, r)

# ─────────────────────────────────────────────
#  CAMERA with lag
# ─────────────────────────────────────────────
class Camera:
    def __init__(self):
        self.x = SCREEN_W // 2
        self.y = SCREEN_H // 2
        self.target_x = SCREEN_W // 2
        self.target_y = SCREEN_H // 2
        self.lag = 0.08  # lower = more lag
    
    def update(self, player_x, player_y):
        self.target_x = player_x
        self.target_y = player_y
        self.x = lerp(self.x, self.target_x, self.lag)
        self.y = lerp(self.y, self.target_y, self.lag)
    
    def apply(self, x, y):
        # Offset from center of screen
        offset_x = self.x - SCREEN_W // 2
        offset_y = self.y - SCREEN_H // 2
        return x - offset_x, y - offset_y
    
    def get_shake_offset(self, shake_timer):
        if shake_timer > 0:
            mag = int(shake_timer * 0.4)
            return random.randint(-mag, mag), random.randint(-mag, mag)
        return 0, 0

# ─────────────────────────────────────────────
#  MOUSE TRACKER for stress
# ─────────────────────────────────────────────
class MouseTracker:
    def __init__(self):
        self.pos_history = deque(maxlen=15)
        self.jitter = 0.0
        
    def update(self):
        mx, my = pygame.mouse.get_pos()
        self.pos_history.append((mx, my))
        # Calculate jitter (rapid direction changes)
        if len(self.pos_history) >= 3:
            jitter_score = 0
            hist = list(self.pos_history)
            for i in range(2, len(hist)):
                dx1 = hist[i-1][0] - hist[i-2][0]
                dy1 = hist[i-1][1] - hist[i-2][1]
                dx2 = hist[i][0] - hist[i-1][0]
                dy2 = hist[i][1] - hist[i-1][1]
                # Check for direction reversal
                if (dx1 * dx2 < 0 and abs(dx1) > 2 and abs(dx2) > 2) or \
                   (dy1 * dy2 < 0 and abs(dy1) > 2 and abs(dy2) > 2):
                    jitter_score += 1
            self.jitter = min(1.0, jitter_score / 5.0)
        else:
            self.jitter = 0.0
        return self.jitter

class ShadowEntity:
    def __init__(self, img):
        self.img = img
        edge = random.choice(['top', 'bottom', 'left', 'right'])
        if edge == 'top':    self.x, self.y = random.randint(0, SCREEN_W), -ENEMY_SIZE
        elif edge == 'bottom': self.x, self.y = random.randint(0, SCREEN_W), SCREEN_H + ENEMY_SIZE
        elif edge == 'left':  self.x, self.y = -ENEMY_SIZE, random.randint(0, SCREEN_H)
        else:                 self.x, self.y = SCREEN_W + ENEMY_SIZE, random.randint(0, SCREEN_H)
        self.speed = random.uniform(1.2, 3.0)  # Faster enemies
        angle = random.uniform(0, math.tau)
        self.vx = math.cos(angle) * self.speed
        self.vy = math.sin(angle) * self.speed
        self.wobble = random.uniform(0, math.tau)
        self.rect = pygame.Rect(0, 0, ENEMY_SIZE - 20, ENEMY_SIZE - 20)
        self.alive = True

    def update(self, player_x, player_y, stress_pct):
        # drift toward player more aggressively at high stress
        chase = stress_pct / 100.0
        dx = player_x - self.x
        dy = player_y - self.y
        dist = math.hypot(dx, dy) or 1
        self.vx += (dx / dist) * chase * 0.06
        self.vy += (dy / dist) * chase * 0.06
        spd = math.hypot(self.vx, self.vy)
        max_spd = self.speed * (1 + chase * 2)
        if spd > max_spd:
            self.vx = self.vx / spd * max_spd
            self.vy = self.vy / spd * max_spd
        self.wobble += 0.05
        self.x += self.vx + math.sin(self.wobble) * 0.5
        self.y += self.vy + math.cos(self.wobble) * 0.5
        # despawn if far off screen
        if self.x < -300 or self.x > SCREEN_W + 300 or self.y < -300 or self.y > SCREEN_H + 300:
            self.alive = False
        self.rect.center = (int(self.x), int(self.y))

    def draw(self, surf, stress_pct, shake_x=0, shake_y=0):
        self.draw_at(surf, stress_pct, int(self.x) + shake_x, int(self.y) + shake_y)
    
    def draw_at(self, surf, stress_pct, x, y):
        t = stress_pct / 100.0
        target_alpha = int(160 + 95 * t)
        img = self.img.copy()
        
        # Apply per-pixel alpha to avoid square edges
        if target_alpha < 255:
            try:
                arr = pygame.surfarray.pixels4d(img)
                # Scale alpha channel
                arr[:, :, 3] = (arr[:, :, 3] * (target_alpha / 255.0)).astype(np.uint8)
                del arr
            except:
                pass
        
        angle = math.sin(self.wobble * 0.7) * 15 * t
        img = pygame.transform.rotate(img, angle)
        r = img.get_rect(center=(x, y))
        surf.blit(img, r)

# ─────────────────────────────────────────────
#  CALM ORB
# ─────────────────────────────────────────────
class CalmOrb:
    def __init__(self, img):
        margin = 100
        self.x = random.randint(margin, SCREEN_W - margin)
        self.y = random.randint(margin, SCREEN_H - margin)
        self.img = img
        self.pulse = random.uniform(0, math.tau)
        self.rect = pygame.Rect(0, 0, ORB_SIZE - 20, ORB_SIZE - 20)
        self.alive = True

    def update(self):
        self.pulse += 0.05
        self.rect.center = (int(self.x), int(self.y))

    def draw(self, surf, shake_x=0, shake_y=0):
        self.draw_at(surf, int(self.x) + shake_x, int(self.y) + shake_y)
    
    def draw_at(self, surf, x, y):
        scale = 1.0 + 0.08 * math.sin(self.pulse)
        size = int(ORB_SIZE * scale)
        img = pygame.transform.smoothscale(self.img, (size, size))
        r = img.get_rect(center=(x, y))
        surf.blit(img, r)

# ─────────────────────────────────────────────
#  CHALLENGE SYSTEM
# ─────────────────────────────────────────────
CHALLENGES = [
    {
        "name": "BREATHE",
        "desc": "Stay completely still…",
        "duration": 4.0,
        "check": "still",
        "reward": -22,
        "penalty": 15,
    },
    {
        "name": "FOCUS",
        "desc": "Reach the light…",
        "duration": 6.0,
        "check": "reach_target",
        "reward": -18,
        "penalty": 12,
    },
    {
        "name": "LET GO",
        "desc": "Press SPACE — just once.",
        "duration": 5.0,
        "check": "space_once",
        "reward": -20,
        "penalty": 14,
    },
    {
        "name": "STILL MIND",
        "desc": "Move gently… no rushing.",
        "duration": 5.0,
        "check": "slow_move",
        "reward": -20,
        "penalty": 14,
    },
]

class Challenge:
    def __init__(self, data, player_x, player_y):
        self.data = data
        self.timer = data["duration"] * FPS
        self.total = self.timer
        self.done = False
        self.success = False
        self.still_frames = 0
        self.slow_frames = 0
        self.space_count = 0
        # target for FOCUS
        margin = 120
        self.target_x = random.randint(margin, SCREEN_W - margin)
        self.target_y = random.randint(margin, SCREEN_H - margin)
        self.last_player = (player_x, player_y)

    def update(self, player, keys_just_pressed, space_pressed):
        self.timer -= 1
        if self.timer <= 0:
            self.done = True
            return
        check = self.data["check"]
        px, py = player.x, player.y
        dx = px - self.last_player[0]
        dy = py - self.last_player[1]
        moved = math.hypot(dx, dy)
        self.last_player = (px, py)

        if check == "still":
            if moved < 0.5:
                self.still_frames += 1
            else:
                self.still_frames = max(0, self.still_frames - 2)
            if self.still_frames >= self.data["duration"] * FPS * 0.8:
                self.success = True
                self.done = True

        elif check == "reach_target":
            dist = math.hypot(px - self.target_x, py - self.target_y)
            if dist < 50:
                self.success = True
                self.done = True

        elif check == "space_once":
            if space_pressed:
                self.space_count += 1
            if self.space_count == 1 and self.timer < self.total - FPS:
                self.success = True
                self.done = True
            elif self.space_count > 1:
                self.done = True  # failed (pressed too many times)

        elif check == "slow_move":
            if moved < 2.0:
                self.slow_frames += 1
            else:
                self.slow_frames = max(0, self.slow_frames - 3)
            if self.slow_frames >= self.data["duration"] * FPS * 0.75:
                self.success = True
                self.done = True

    def draw(self, surf):
        t = self.timer / self.total
        # background panel
        panel_w, panel_h = 420, 110
        panel = pygame.Surface((panel_w, panel_h), pygame.SRCALPHA)
        panel.fill((10, 10, 30, 180))
        sx = (SCREEN_W - panel_w) // 2
        sy = 30
        surf.blit(panel, (sx, sy))
        # title
        font_big = pygame.font.SysFont("Georgia", 28, bold=True)
        font_sm  = pygame.font.SysFont("Georgia", 18)
        name_surf = font_big.render(self.data["name"], True, (220, 200, 255))
        surf.blit(name_surf, (sx + panel_w//2 - name_surf.get_width()//2, sy + 8))
        desc_surf = font_sm.render(self.data["desc"], True, (180, 170, 200))
        surf.blit(desc_surf, (sx + panel_w//2 - desc_surf.get_width()//2, sy + 44))
        # timer bar
        bar_w = int((panel_w - 40) * t)
        pygame.draw.rect(surf, (60, 50, 80), (sx + 20, sy + 78, panel_w - 40, 16), border_radius=8)
        bar_col = lerp_color((220, 80, 80), (100, 200, 255), t)
        pygame.draw.rect(surf, bar_col, (sx + 20, sy + 78, bar_w, 16), border_radius=8)
        # FOCUS: draw target circle
        if self.data["check"] == "reach_target":
            alpha = int(120 + 80 * abs(math.sin(pygame.time.get_ticks() * 0.004)))
            s = pygame.Surface((100, 100), pygame.SRCALPHA)
            pygame.draw.circle(s, (100, 230, 255, alpha), (50, 50), 48, 3)
            pygame.draw.circle(s, (200, 255, 255, alpha // 2), (50, 50), 30)
            surf.blit(s, (int(self.target_x) - 50, int(self.target_y) - 50))

# ─────────────────────────────────────────────
#  GAME
# ─────────────────────────────────────────────
class Game:
    def __init__(self, screen):
        self.screen = screen
        self.clock  = pygame.time.Clock()
        self.state  = STATE_MENU
        self._load_assets()
        self._init_game()

    def _load_assets(self):
        # backgrounds
        self.bg_calm    = load_img("Gemini_Generated_Image_ay6420ay6420ay64.png",  (SCREEN_W, SCREEN_H))
        self.bg_chaotic = load_img("Gemini_Generated_Image_quetskquetskquet.png",  (SCREEN_W, SCREEN_H))
        self.bg_menu    = load_img("Gemini_Generated_Image_p42g7zp42g7zp42g.png",  (SCREEN_W, SCREEN_H))
        # player
        player_img = load_img("Gemini_Generated_Image_qhr3agqhr3agqhr3.png",
                               (PLAYER_SIZE, PLAYER_SIZE), colorkey=(255, 255, 255))
        self.player_img = player_img
        # enemy
        self.enemy_img  = load_img("Gemini_Generated_Image_yyb53iyyb53iyyb5.png",
                                    (ENEMY_SIZE, ENEMY_SIZE), colorkey=(255, 255, 255))
        # orb (black bg — strip with colorkey)
        self.orb_img    = load_img("Gemini_Generated_Image_qpi7v3qpi7v3qpi7.png",
                                    (ORB_SIZE, ORB_SIZE), colorkey=(0, 0, 0))
        # new atmosphere effects
        self.fog_img    = load_img("Gemini_Generated_Image_ezsoxsezsoxsezso.png",
                                    (SCREEN_W, SCREEN_H))
        self.noise_img  = load_img("Gemini_Generated_Image_h06ucnh06ucnh06u.png",
                                    (SCREEN_W, SCREEN_H))
        self.glow_img   = load_img("Gemini_Generated_Image_mtd2gzmtd2gzmtd2.png",
                                    (400, 400), colorkey=(0, 0, 0))
        # fonts
        self.font_title  = pygame.font.SysFont("Georgia", 72, bold=True)
        self.font_large  = pygame.font.SysFont("Georgia", 36, bold=True)
        self.font_medium = pygame.font.SysFont("Georgia", 26)
        self.font_small  = pygame.font.SysFont("Georgia", 20)
        self.font_tiny   = pygame.font.SysFont("Georgia", 16)

    def _init_game(self):
        self.player    = Player(self.player_img)
        self.stress    = 30.0   # start at 30 %
        self.time_left = GAME_DURATION * FPS
        self.enemies   : list[ShadowEntity] = []
        self.orbs      : list[CalmOrb]      = []
        self.particles : list[Particle]     = []
        self.challenge : Challenge | None   = None
        self.challenge_cooldown = random.randint(CHALLENGE_INTERVAL_MIN * FPS,
                                                  CHALLENGE_INTERVAL_MAX * FPS)
        self.enemy_spawn_timer  = 80   # Faster enemy spawns
        self.orb_spawn_timer    = 150
        self.shake_timer = 0
        self.vignette   = self._make_vignette()
        # new systems
        self.camera = Camera()
        self.mouse_tracker = MouseTracker()
        self.breathing = False
        self.breath_timer = 0
        self.fog_offset = 0.0
        self.noise_alpha = 0

    def _make_vignette(self):
        s = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        cx, cy = SCREEN_W // 2, SCREEN_H // 2
        for r in range(max(SCREEN_W, SCREEN_H), 0, -2):
            t = max(0, (r - 300) / 600)
            alpha = int(160 * t * t)
            if alpha <= 0:
                continue
            pygame.draw.ellipse(s, (0, 0, 0, 0), (cx - r, cy - r*0.7, r*2, r*1.4))
        # simpler: radial gradient approximated by concentric rects
        for i in range(30):
            t = i / 30
            alpha = int(t * t * 180)
            border = int(i * 18)
            rect = pygame.Rect(border, border, SCREEN_W - 2*border, SCREEN_H - 2*border)
            pygame.draw.rect(s, (0, 0, 0, alpha), rect, width=18)
        return s

    def _warp_surface(self, surf, stress_t):
        """Apply wave deformation to surface based on stress level"""
        # Scale down for performance, then scale back up
        w, h = surf.get_size()
        # Create displacement map based on sine waves
        warped = pygame.Surface((w, h), pygame.SRCALPHA)
        warped.blit(surf, (0, 0))
        
        # Apply wave distortion
        time = pygame.time.get_ticks() / 1000.0
        wave_amp = int(10 + stress_t * 30)  # amplitude increases with stress
        wave_freq = 0.02 + stress_t * 0.03
        wave_speed = 2.0 + stress_t * 3.0
        
        # Horizontal wave displacement
        for y in range(0, h, 4):  # step by 4 for performance
            offset_x = int(wave_amp * math.sin(y * wave_freq + time * wave_speed))
            # Fade offset toward edges
            edge_fade = min(1.0, min(y, h - y) / 80.0)
            offset_x = int(offset_x * edge_fade)
            
            if abs(offset_x) > 0:
                # Extract strip and blit with offset
                strip = surf.subsurface((0, y, w, 4))
                # Clear destination area
                pygame.draw.rect(warped, (0, 0, 0, 0), (0, y, w, 4))
                warped.blit(strip, (offset_x, y))
        
        # Vertical wave displacement (subtle)
        for x in range(0, w, 8):  # step by 8 for performance
            offset_y = int(wave_amp * 0.5 * math.sin(x * wave_freq * 1.5 + time * wave_speed * 0.7))
            edge_fade = min(1.0, min(x, w - x) / 60.0)
            offset_y = int(offset_y * edge_fade)
            
            if abs(offset_y) > 0:
                strip = surf.subsurface((x, 0, 8, h))
                pygame.draw.rect(warped, (0, 0, 0, 0), (x, 0, 8, h))
                warped.blit(strip, (x, offset_y))
        
        return warped

    def _apply_chromatic_aberration(self, stress_t):
        """RGB split effect - channels separate at high stress"""
        intensity = (stress_t - 0.4) / 0.6  # 0 to 1
        offset = int(8 * intensity)
        
        # Extract screen content
        screen_copy = self.screen.copy()
        
        # Create RGB channel offsets
        red = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        green = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        blue = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        
        red.blit(screen_copy, (-offset, 0))
        green.blit(screen_copy, (0, 0))
        blue.blit(screen_copy, (offset, 0))
        
        # Blend channels back
        result = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        result.fill((0, 0, 0, 255))
        
        # Apply with partial opacity
        blend_alpha = int(60 * intensity)
        red.set_alpha(blend_alpha)
        blue.set_alpha(blend_alpha)
        
        self.screen.blit(red, (0, 0), special_flags=pygame.BLEND_ADD)
        self.screen.blit(blue, (0, 0), special_flags=pygame.BLEND_ADD)

    def _apply_motion_blur(self, intensity):
        """Directional blur based on player movement"""
        if not hasattr(self, '_prev_screen'):
            self._prev_screen = None
        
        if self._prev_screen:
            # Blend previous frame with current
            blur_surf = self._prev_screen.copy()
            blur_surf.set_alpha(int(40 * intensity))
            self.screen.blit(blur_surf, (0, 0))
        
        # Store current frame for next blur
        self._prev_screen = self.screen.copy()
        self._prev_screen.set_alpha(128)

    def _apply_depth_blur(self, stress_t):
        """Blur at screen edges simulating depth of field / tunnel vision"""
        intensity = (stress_t - 0.3) / 0.7
        blur_radius = int(15 * intensity)
        
        if blur_radius < 3:
            return
        
        # Create edge blur mask
        edge_blur = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        
        # Draw gradient from edges
        cx, cy = SCREEN_W // 2, SCREEN_H // 2
        max_dist = math.sqrt(cx**2 + cy**2)
        
        for r in range(max_dist, max_dist - blur_radius * 3, -max(1, blur_radius // 3)):
            dist_ratio = (max_dist - r) / (blur_radius * 3)
            if dist_ratio > 1:
                break
            alpha = int(100 * dist_ratio * intensity)
            # Draw border that gets blurrier
            rect = pygame.Rect(cx - r, cy - r * 0.75, r * 2, r * 1.5)
            pygame.draw.ellipse(edge_blur, (0, 0, 0, alpha), rect, width=blur_radius // 2)
        
        edge_blur.set_alpha(int(40 * intensity))
        self.screen.blit(edge_blur, (0, 0))

    # ── MAIN LOOP ──────────────────────────────
    def run(self):
        while True:
            dt_events = pygame.event.get()
            space_just = False
            for ev in dt_events:
                if ev.type == pygame.QUIT:
                    pygame.quit(); sys.exit()
                if ev.type == pygame.KEYDOWN:
                    if ev.key == pygame.K_ESCAPE:
                        pygame.quit(); sys.exit()
                    if ev.key == pygame.K_SPACE:
                        space_just = True
                    if self.state in (STATE_WIN, STATE_LOSE):
                        if ev.key == pygame.K_RETURN:
                            self._init_game()
                            self.state = STATE_PLAYING
                        if ev.key == pygame.K_m:
                            self._init_game()
                            self.state = STATE_MENU
                    if self.state == STATE_MENU:
                        if ev.key == pygame.K_RETURN:
                            self._init_game()
                            self.state = STATE_PLAYING
                if ev.type == pygame.MOUSEBUTTONDOWN and self.state == STATE_MENU:
                    self._init_game()
                    self.state = STATE_PLAYING

            keys = pygame.key.get_pressed()
            
            # Track mouse for stress (only in gameplay)
            mouse_jitter = 0.0
            if self.state == STATE_PLAYING:
                mouse_jitter = self.mouse_tracker.update()
                # Breathing mechanic: hold SPACE
                self.breathing = keys[pygame.K_SPACE]
            else:
                self.breathing = False

            if   self.state == STATE_MENU:    self._update_menu()
            elif self.state == STATE_PLAYING: self._update_game(keys, space_just, mouse_jitter)
            elif self.state == STATE_WIN:     self._update_end()
            elif self.state == STATE_LOSE:    self._update_end()

            self.clock.tick(FPS)

    # ── MENU ───────────────────────────────────
    def _update_menu(self):
        self.screen.blit(self.bg_menu, (0, 0))
        # dark overlay
        ov = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        ov.fill((10, 5, 25, 140))
        self.screen.blit(ov, (0, 0))

        t = pygame.time.get_ticks() / 1000.0
        # title
        title = self.font_title.render("MINDSCAPE", True, (230, 220, 255))
        glow  = pygame.Surface(title.get_size(), pygame.SRCALPHA)
        glow.fill((0, 0, 0, 0))
        for i in range(4):
            gs = self.font_title.render("MINDSCAPE", True, (150, 120, 255))
            gs.set_alpha(30 - i * 7)
            glow.blit(gs, (i * 2 - 4, i * 2 - 4))
        tx = SCREEN_W // 2 - title.get_width() // 2
        ty = SCREEN_H // 2 - 160
        self.screen.blit(glow, (tx - 4, ty - 4))
        self.screen.blit(title, (tx, ty))

        sub = self.font_medium.render("A contemplative journey within", True, (180, 170, 210))
        self.screen.blit(sub, (SCREEN_W//2 - sub.get_width()//2, ty + 90))

        pulse = 0.6 + 0.4 * abs(math.sin(t * 1.4))
        start_col = tuple(int(c * pulse) for c in (200, 190, 255))
        start = self.font_large.render("[ Press ENTER or Click to Begin ]", True, start_col)
        self.screen.blit(start, (SCREEN_W//2 - start.get_width()//2, ty + 160))

        tips = [
            "Move with  W A S D  or Arrow Keys",
            "Hold SPACE to breathe deeply and restore calm",
            "Move mouse SMOOTHLY — erratic motion increases stress",
            "Answer the challenges to restore calm",
            "Keep your stress below 100 % for 60 seconds",
        ]
        for i, tip in enumerate(tips):
            s = self.font_small.render(tip, True, (140, 130, 170))
            self.screen.blit(s, (SCREEN_W//2 - s.get_width()//2, ty + 260 + i * 30))

        pygame.display.flip()

    # ── GAME UPDATE ────────────────────────────
    def _update_game(self, keys, space_just, mouse_jitter=0.0):
        # ─ camera ─
        self.camera.update(self.player.x, self.player.y)
        
        # ─ player ─
        self.player.update(keys, self.breathing)

        # ─ stress ─
        # Erratic movement adds stress
        if self.player.erratic > 0.4:
            self.stress = min(MAX_STRESS, self.stress + STRESS_ERRATIC_GAIN * (self.player.erratic * 2))
        # Mouse jitter adds stress
        if mouse_jitter > 0.3:
            self.stress = min(MAX_STRESS, self.stress + 0.08 * mouse_jitter)
        # Breathing reduces stress significantly
        if self.breathing:
            self.breath_timer += 1
            # Breathe in (first 60 frames) vs breathe out
            breath_phase = (self.breath_timer % 120) / 120.0
            if breath_phase < 0.5:
                # Inhale - build up calm
                self.stress = max(0, self.stress - 0.15)
            else:
                # Exhale - release stress faster
                self.stress = max(0, self.stress - 0.25)
        else:
            self.breath_timer = 0
            self.stress = max(0, self.stress - STRESS_PASSIVE_DECAY)

        # ─ challenge ─
        if self.challenge:
            self.challenge.update(self.player, keys, space_just)
            if self.challenge.done:
                if self.challenge.success:
                    self.stress = max(0, self.stress + self.challenge.data["reward"])
                    for _ in range(20):
                        self.particles.append(Particle(self.player.x, self.player.y, calm=True))
                else:
                    self.stress = min(MAX_STRESS, self.stress + self.challenge.data["penalty"])
                    for _ in range(20):
                        self.particles.append(Particle(self.player.x, self.player.y, calm=False))
                self.challenge = None
                self.challenge_cooldown = random.randint(CHALLENGE_INTERVAL_MIN * FPS,
                                                          CHALLENGE_INTERVAL_MAX * FPS)
        else:
            self.challenge_cooldown -= 1
            if self.challenge_cooldown <= 0:
                data = random.choice(CHALLENGES)
                self.challenge = Challenge(data, self.player.x, self.player.y)

        # ─ enemies ─
        self.enemy_spawn_timer -= 1
        if self.enemy_spawn_timer <= 0:
            max_enemies = 3 + int(self.stress / 20)  # More enemies allowed
            if len(self.enemies) < max_enemies:
                self.enemies.append(ShadowEntity(self.enemy_img))
            self.enemy_spawn_timer = max(25, 100 - int(self.stress * 0.8))  # Faster spawns at high stress

        stress_pct = self.stress
        for e in self.enemies:
            e.update(self.player.x, self.player.y, stress_pct)
            if e.alive and e.rect.colliderect(self.player.rect):
                self.stress = min(MAX_STRESS, self.stress + STRESS_HIT)
                e.alive = False
                self.shake_timer = 20
                for _ in range(15):
                    self.particles.append(Particle(self.player.x, self.player.y, calm=False))
        self.enemies = [e for e in self.enemies if e.alive]

        # ─ orbs ─
        self.orb_spawn_timer -= 1
        if self.orb_spawn_timer <= 0:
            if len(self.orbs) < 3:
                self.orbs.append(CalmOrb(self.orb_img))
            self.orb_spawn_timer = random.randint(120, 220)  # Orbs spawn faster

        for orb in self.orbs:
            orb.update()
            if orb.alive and orb.rect.colliderect(self.player.rect):
                self.stress = max(0, self.stress - STRESS_ORB)
                orb.alive = False
                for _ in range(18):
                    self.particles.append(Particle(self.player.x, self.player.y, calm=True))
        self.orbs = [o for o in self.orbs if o.alive]

        # ─ particles ─
        for p in self.particles:
            p.update()
        self.particles = [p for p in self.particles if p.life > 0]

        # ─ screen shake ─
        shake_x, shake_y = self.camera.get_shake_offset(self.shake_timer)
        if self.shake_timer > 0:
            self.shake_timer -= 1
        
        # ─ fog animation ─
        self.fog_offset += 0.2 + (self.stress / 100.0) * 0.5
        
        # ─ noise intensity based on stress ─
        self.noise_alpha = int((self.stress / 100.0) ** 2 * 180)

        # ─ timer ─
        self.time_left -= 1
        if self.time_left <= 0:
            self.state = STATE_WIN
        if self.stress >= MAX_STRESS:
            self.state = STATE_LOSE

        self._draw_game()

    def _draw_game(self):
        t_stress = self.stress / 100.0
        
        # Fixed background with stress-based warping (no parallax)
        shake_x, shake_y = self.camera.get_shake_offset(self.shake_timer)
        
        # ── blend backgrounds with stress warp deformation ──
        calm_alpha = int(255 * (1 - t_stress))
        
        # Apply warp deformation to chaotic background based on stress
        if t_stress > 0.2:
            # Create warped version of chaotic bg
            chaotic_warped = self._warp_surface(self.bg_chaotic, t_stress)
            self.screen.blit(chaotic_warped, (shake_x, shake_y))
        else:
            self.screen.blit(self.bg_chaotic, (shake_x, shake_y))
        
        # Calm overlay (always fixed, no warp)
        calm_surf = self.bg_calm.copy()
        calm_surf.set_alpha(calm_alpha)
        self.screen.blit(calm_surf, (shake_x, shake_y))

        # ── atmospheric haze (soft gradient overlay) ──
        haze = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        haze_alpha = int(30 + t_stress * 40)
        # Top to bottom gradient
        for y in range(0, SCREEN_H, 4):
            grad_t = y / SCREEN_H
            alpha = int(haze_alpha * (0.3 + 0.7 * grad_t))
            pygame.draw.rect(haze, (20, 15, 40, alpha), (0, y, SCREEN_W, 4))
        self.screen.blit(haze, (0, 0))

        # ── distant fog layer (fixed position, no parallax) ──
        fog_distant_alpha = int(20 + t_stress * 60)
        if fog_distant_alpha > 0:
            fog_dist = pygame.transform.smoothscale(self.fog_img, (SCREEN_W, SCREEN_H))
            # Apply soft circular mask vignette to fog
            fog_mask = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
            cx, cy = SCREEN_W // 2, SCREEN_H // 2
            for r in range(max(SCREEN_W, SCREEN_H) // 2, 0, -8):
                t_mask = r / (max(SCREEN_W, SCREEN_H) // 2)
                alpha = int(255 * (0.4 + 0.6 * (1 - t_mask ** 2)))  # Feathered edge
                pygame.draw.ellipse(fog_mask, (255, 255, 255, alpha), 
                    (cx - r * 1.2, cy - r * 0.8, r * 2.4, r * 1.6))
            fog_dist.blit(fog_mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            fog_dist.set_alpha(fog_distant_alpha)
            fog_dist_x = int((self.fog_offset * 0.3) % SCREEN_W)
            self.screen.blit(fog_dist, (-fog_dist_x, 0))
            self.screen.blit(fog_dist, (-fog_dist_x + SCREEN_W, 0))

        # ── chromatic aberration (RGB split at high stress) ──
        if t_stress > 0.4:
            self._apply_chromatic_aberration(t_stress)
        
        # ── motion blur based on player velocity ──
        player_vel = math.sqrt(self.player.vx**2 + self.player.vy**2)
        if player_vel > 3.0:
            self._apply_motion_blur(min(1.0, (player_vel - 3.0) / 4.0))
        
        # ── colour mood overlay based on stress ──
        col_ov = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        red_alpha = int(40 * t_stress ** 1.5)
        col_ov.fill((100, 20, 40, red_alpha))
        if t_stress > 0.3:
            self.screen.blit(col_ov, (0, 0), special_flags=pygame.BLEND_MULT)
        else:
            self.screen.blit(col_ov, (0, 0))

        # ── orbs with soft glow behind (fixed world position) ──
        for orb in self.orbs:
            ox, oy = orb.x + shake_x, orb.y + shake_y
            # Soft glow behind orb - smaller
            glow = pygame.transform.smoothscale(self.glow_img, (40, 40))
            glow.set_alpha(80)
            self.screen.blit(glow, (ox - 30, oy - 30), special_flags=pygame.BLEND_ADD)
            orb.draw_at(self.screen, ox, oy)

        # ── enemies ──
        for e in self.enemies:
            ex, ey = e.x + shake_x, e.y + shake_y
            e.draw_at(self.screen, self.stress, ex, ey)

        # ── player with multi-layer glow ──
        px, py = self.player.x + shake_x, self.player.y + shake_y
        
        # Multi-pass glow effect (bloom) with soft radial falloff - SMALLER
        calm_pct = 1.0 - t_stress
        base_glow = int(100 + 80 * calm_pct)
        for i, scale in enumerate([1.8, 1.4, 1.1]):  # Reduced from [2.5, 2.0, 1.5]
            glow_size = int((70 + 50 * calm_pct) * scale)  # Reduced base size
            glow_alpha = int(base_glow * (0.3 - i * 0.08))
            if glow_alpha > 0:
                glow_scaled = pygame.transform.smoothscale(self.glow_img, (glow_size, glow_size))
                # Apply circular mask to make glow round, not square
                glow_mask = pygame.Surface((glow_size, glow_size), pygame.SRCALPHA)
                cx = cy = glow_size // 2
                for r in range(glow_size // 2, 0, -2):
                    t_glow = r / (glow_size // 2)
                    alpha = int(255 * (1 - t_glow ** 0.7))  # Very soft falloff
                    pygame.draw.circle(glow_mask, (255, 255, 255, alpha), (cx, cy), r)
                glow_scaled.blit(glow_mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
                # Pulsing effect
                pulse = 1.0 + 0.1 * math.sin(pygame.time.get_ticks() * 0.004 + i * 0.5)
                final_size = int(glow_size * pulse)
                if abs(final_size - glow_size) > 2:
                    glow_scaled = pygame.transform.smoothscale(glow_scaled, (final_size, final_size))
                gx = int(px - final_size // 2)
                gy = int(py - final_size // 2)
                self.screen.blit(glow_scaled, (gx, gy), special_flags=pygame.BLEND_ADD)
        
        self.player.draw_at(self.screen, self.stress, px, py)

        # ── particles ──
        for p in self.particles:
            px_part, py_part = p.x + shake_x, p.y + shake_y
            p.draw_at(self.screen, px_part, py_part)
        
        # ── near fog layer (dense, fast scroll, no parallax) ──
        fog_near_alpha = int(15 + t_stress * 80)
        if fog_near_alpha > 0:
            fog_near = pygame.transform.smoothscale(self.fog_img, (SCREEN_W + 200, SCREEN_H))
            # Create cloud-like patches instead of full rectangle
            fog_patch = pygame.Surface((SCREEN_W + 200, SCREEN_H), pygame.SRCALPHA)
            # Generate soft cloud blobs
            num_clouds = 5
            for i in range(num_clouds):
                cx = int((i + 0.5) * (SCREEN_W + 200) / num_clouds + 80 * math.sin(self.fog_offset * 0.02 + i))
                cy = int(SCREEN_H // 2 + 60 * math.sin(self.fog_offset * 0.015 + i * 1.5))
                radius = int(140 + 40 * math.sin(self.fog_offset * 0.01 + i * 0.7))
                for r in range(radius, 0, -6):
                    t_blob = r / radius
                    alpha = int(200 * (1 - t_blob ** 0.5))  # Soft falloff
                    pygame.draw.ellipse(fog_patch, (255, 255, 255, alpha),
                        (cx - r * 1.4, cy - r * 0.9, r * 2.8, r * 1.8))
            fog_near.blit(fog_patch, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            fog_near.set_alpha(fog_near_alpha)
            fog_near_x = int((self.fog_offset * 0.8) % (SCREEN_W + 200)) - 100
            fog_near_y = int(15 * math.sin(self.fog_offset * 0.01))
            self.screen.blit(fog_near, (-fog_near_x, fog_near_y))
            self.screen.blit(fog_near, (-fog_near_x + SCREEN_W + 200, fog_near_y))

        # ── animated noise grain (flickering film effect) ──
        if self.noise_alpha > 0:
            noise = self.noise_img.copy()
            # Apply soft vignette to noise so edges fade
            noise_w, noise_h = noise.get_size()
            noise_vignette = pygame.Surface((noise_w, noise_h), pygame.SRCALPHA)
            cx, cy = noise_w // 2, noise_h // 2
            max_r = max(noise_w, noise_h) // 2
            for r in range(max_r, max_r - 150, -3):
                t_edge = (max_r - r) / 150.0
                alpha = int(255 * (1 - t_edge ** 2))  # Soft edge falloff
                pygame.draw.rect(noise_vignette, (255, 255, 255, alpha), 
                    (cx - r, cy - r * 0.75, r * 2, r * 1.5), width=3)
            noise.blit(noise_vignette, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            # Flicker effect
            flicker = 0.8 + 0.2 * random.random()
            noise.set_alpha(int(self.noise_alpha * flicker))
            self.screen.blit(noise, (0, 0))

        # ── depth of field blur at screen edges (bokeh effect) ──
        if t_stress > 0.3:
            self._apply_depth_blur(t_stress)
        
        # ── dynamic vignette with soft edges ──
        vig_alpha = int(60 + 100 * t_stress)
        if vig_alpha > 0:
            vig = self.vignette.copy()
            vig.set_alpha(vig_alpha)
            self.screen.blit(vig, (0, 0))

        # ── challenge ──
        if self.challenge:
            self.challenge.draw(self.screen)

        # ── HUD ──
        self._draw_hud()

        pygame.display.flip()

    def _draw_hud(self):
        t_stress = self.stress / 100.0
        seconds   = math.ceil(self.time_left / FPS)

        # ── breathing indicator ──
        if self.breathing:
            breath_phase = (self.breath_timer % 120) / 120.0
            phase_name = "INHALE" if breath_phase < 0.5 else "EXHALE"
            pulse = 0.7 + 0.3 * math.sin(self.breath_timer * 0.05)
            breath_col = tuple(int(c * pulse) for c in (150, 255, 200))
            breath_txt = self.font_medium.render(f"[{phase_name}]", True, breath_col)
            self.screen.blit(breath_txt, (SCREEN_W // 2 - breath_txt.get_width() // 2, SCREEN_H - 100))

        # ── stress bar ──
        bar_x, bar_y, bar_w, bar_h = 20, SCREEN_H - 44, 300, 22
        # bg track
        pygame.draw.rect(self.screen, (30, 20, 40), (bar_x, bar_y, bar_w, bar_h), border_radius=11)
        # fill
        fill_w = int(bar_w * t_stress)
        if fill_w > 0:
            col = lerp_color((60, 160, 240), (220, 40, 60), t_stress)
            pygame.draw.rect(self.screen, col, (bar_x, bar_y, fill_w, bar_h), border_radius=11)
        # border
        pygame.draw.rect(self.screen, (120, 100, 160), (bar_x, bar_y, bar_w, bar_h), 2, border_radius=11)
        # label
        label = self.font_tiny.render(f"STRESS  {int(self.stress)} %", True, (200, 190, 220))
        self.screen.blit(label, (bar_x + 6, bar_y - 20))

        # ── calm orb icons (stress as petals) ──
        calm_pct = 100 - self.stress
        calm_col = lerp_color((220, 40, 60), (100, 210, 255), calm_pct / 100)
        cp_label = self.font_tiny.render(f"CALM  {int(calm_pct)} %", True, calm_col)
        self.screen.blit(cp_label, (bar_x + bar_w + 16, bar_y))

        # ── timer ──
        timer_col = (200, 190, 255) if seconds > 15 else lerp_color((220, 40, 40), (200, 190, 255),
                                                                      seconds / 15)
        t_surf = self.font_large.render(f"{seconds:02d}s", True, timer_col)
        self.screen.blit(t_surf, (SCREEN_W - t_surf.get_width() - 20, 16))
        t_lbl  = self.font_tiny.render("REMAINING", True, (140, 130, 170))
        self.screen.blit(t_lbl, (SCREEN_W - t_lbl.get_width() - 20, 56))
        
        # ── controls hint ──
        hint = self.font_tiny.render("WASD = Move | SPACE = Breathe | MOUSE smoothness matters", True, (100, 90, 130))
        self.screen.blit(hint, (20, SCREEN_H - 70))

    # ── END SCREEN ─────────────────────────────
    def _update_end(self):
        win = self.state == STATE_WIN

        bg = self.bg_calm if win else self.bg_chaotic
        self.screen.blit(bg, (0, 0))
        ov = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        ov.fill((5, 5, 20, 160) if win else (20, 0, 0, 180))
        self.screen.blit(ov, (0, 0))

        t = pygame.time.get_ticks() / 1000.0
        if win:
            pulse = 0.85 + 0.15 * math.sin(t * 2)
            col   = tuple(int(c * pulse) for c in (200, 240, 255))
            headline = "YOU FOUND PEACE"
            sub1     = "The Mindscape has been restored."
            sub2     = "Calm endures."
        else:
            col      = (240, 100, 100)
            headline = "OVERCOME BY CHAOS"
            sub1     = "Stress consumed the Mindscape."
            sub2     = "Breathe. Try again."

        h_surf = self.font_title.render(headline, True, col)
        self.screen.blit(h_surf, (SCREEN_W//2 - h_surf.get_width()//2, SCREEN_H//2 - 130))

        s1 = self.font_medium.render(sub1, True, (190, 180, 220))
        self.screen.blit(s1, (SCREEN_W//2 - s1.get_width()//2, SCREEN_H//2 - 30))
        s2 = self.font_medium.render(sub2, True, (160, 150, 190))
        self.screen.blit(s2, (SCREEN_W//2 - s2.get_width()//2, SCREEN_H//2 + 20))

        p1 = self.font_small.render("[ ENTER ] Play Again     [ M ] Main Menu", True, (140, 130, 160))
        self.screen.blit(p1, (SCREEN_W//2 - p1.get_width()//2, SCREEN_H//2 + 110))

        pygame.display.flip()
        self.clock.tick(FPS)


# ─────────────────────────────────────────────
#  ENTRY POINT
# ─────────────────────────────────────────────
def main():
    pygame.init()
    pygame.display.set_caption("Mindscape")
    screen = pygame.display.set_mode((SCREEN_W, SCREEN_H))
    try:
        icon = load_img("Gemini_Generated_Image_qhr3agqhr3agqhr3.png", (32, 32), colorkey=(255, 255, 255))
        pygame.display.set_icon(icon)
    except Exception:
        pass
    game = Game(screen)
    game.run()

if __name__ == "__main__":
    main()
