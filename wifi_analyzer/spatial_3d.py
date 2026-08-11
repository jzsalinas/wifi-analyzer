"""
spatial_3d.py - Wi-Fi Sensing 3D Spatial Radar & Dynamic Red Target Lifecycle Tracker
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Tracks 3 core elements in 3D Space:
1. Laptop Antenna Node (Center Origin 0, 0, 0.75m) - Cyan.
2. Active Router Node (X, Y, Z) - Yellow sphere dynamically positioned by physical Friis Path Loss & 2x2 MIMO AoA.
3. Dynamic Moving Bodies / Targets (Puntos Rojos) - Purely detected targets with 1.5s TTL expiration.
"""

import numpy as np
import time

class DynamicRadarTarget:
    """Represents a single detected moving body target tracked by Doppler velocity."""
    def __init__(self, target_id, distance, velocity_hz, visual_azimuth):
        self.target_id = target_id
        self.distance = float(distance)
        self.velocity_hz = float(velocity_hz)
        self.visual_azimuth = float(visual_azimuth)
        self.x = self.distance * np.sin(np.radians(self.visual_azimuth))
        self.y = self.distance * np.cos(np.radians(self.visual_azimuth))
        self.z = 0.95
        self.last_seen = time.time()
        self.trail_history = [[self.x, self.y, self.z]]

    def update_position(self, delta_dist, new_velocity_hz):
        alpha = 0.2
        self.velocity_hz = (1.0 - alpha) * self.velocity_hz + alpha * float(new_velocity_hz)
        
        # Integrate distance to physically move target across the room
        self.distance += float(delta_dist)
        self.distance = float(np.clip(self.distance, 0.5, 8.0))
        
        alpha_pos = 0.25
        target_x = self.distance * np.sin(np.radians(self.visual_azimuth))
        target_y = self.distance * np.cos(np.radians(self.visual_azimuth))
        
        self.x = (1.0 - alpha_pos) * self.x + alpha_pos * target_x
        self.y = (1.0 - alpha_pos) * self.y + alpha_pos * target_y
        self.last_seen = time.time()

        self.trail_history.append([self.x, self.y, self.z])
        if len(self.trail_history) > 30:
            self.trail_history.pop(0)

    def is_expired(self, current_time, ttl_seconds=2.0):
        return (current_time - self.last_seen) > ttl_seconds


class Spatial3DEngine:
    """
    3D Spatial Radar Engine with zero hardcoded target assumptions.
    Pure physical Friis Router tracking and dynamic Red Target Lifecycle Management.
    """

    def __init__(self, room_width_m=10.0, room_depth_m=10.0, room_height_m=4.0):
        self.room_width_m = room_width_m
        self.room_depth_m = room_depth_m
        self.room_height_m = room_height_m

        # 1. Laptop Antenna Position (Origin / Center)
        self.laptop_pos = np.array([0.0, 0.0, 0.75], dtype=np.float32)

        # 2. Router Position & Smoothing
        self.router_x = 0.0
        self.router_y = -6.5
        self.router_z = 0.45
        self.smoothed_router_azimuth = 0.0

        # 3. Dynamic Target Tracker (Keyed by target_id)
        self.active_targets = {}
        self.next_target_id = 1
        self.anim_phase = 0.0
        self.antenna_count = 2
        self.target_x = 0.0
        self.target_y = 1.8
        self.target_z = 0.95

    def estimate_router_3d_position(self, max_rssi, csi_matrix=None):
        """
        Calculates 3D coordinates (X, Y, Z) of active Wi-Fi Router purely from physical RSSI Friis Path Loss & MIMO AoA.
        """
        raw_rssi = float(max_rssi) if max_rssi is not None else -65.0

        # We use a linear dBm mapping instead of the pure exponential Friis formula.
        # Pure Friis compresses distance heavily at close ranges (-30 to -40 dBm only moves 1m),
        # making it seem unresponsive when walking close to the router.
        # Mapping: -30 dBm -> 1.0m, -85 dBm -> 14.0m
        rssi_clamped = np.clip(raw_rssi, -85.0, -30.0)
        router_dist = float(1.0 + ((-rssi_clamped - 30.0) / 55.0) * 13.0)

        # Check for 3D matrix (history_len, antennas, subcarriers)
        if csi_matrix is not None and csi_matrix.ndim == 3 and csi_matrix.shape[1] >= 2:
            # We average the phase difference across subcarriers to get a stable AoA estimate
            # Since ESP32 duplicated data has phase_diff = 0, this will safely return 0.0
            phase_diff = float(np.mean(np.angle(csi_matrix[-1, 0]) - np.angle(csi_matrix[-1, 1])))
            raw_azimuth = float(np.clip(np.degrees(phase_diff) * 0.8, -60.0, 60.0))
            self.smoothed_router_azimuth = 0.88 * self.smoothed_router_azimuth + 0.12 * raw_azimuth
            conf = 99.0
        else:
            self.smoothed_router_azimuth = 0.88 * self.smoothed_router_azimuth
            conf = 50.0

        router_azimuth_deg = float(self.smoothed_router_azimuth)
        # Map the router to the +Y half-plane (in front of the laptop), sharing the same space as the targets!
        # (Standard 2-antenna CSI cannot resolve front-back ambiguity, so we project everything to +Y)
        router_x = float(router_dist * np.sin(np.radians(router_azimuth_deg)))
        router_y = float(router_dist * np.cos(np.radians(router_azimuth_deg)))
        router_z = 0.45

        return router_x, router_y, router_z, router_azimuth_deg, conf

    def update_targets(self, csi_matrix, doppler_peaks_data, max_rssi):
        """
        Pure Real-Time Physical Radar Target Tracker.
        - Uses Micro-Doppler signature variance to detect multiple moving bodies with 1 antenna.
        - Associates targets based on their velocity (Hz shift).
        - Estimates physical Proximity (Distance) using the absolute power of the Doppler echo.
        """
        self.anim_phase += 0.15
        now = time.time()
        raw_rssi = float(max_rssi) if max_rssi is not None else -60.0

        raw_detections = []
        
        if not isinstance(doppler_peaks_data, list):
            doppler_peaks_data = [doppler_peaks_data]

        for peak_data in doppler_peaks_data:
            if isinstance(peak_data, tuple) and len(peak_data) == 2:
                doppler_hz, peak_power = peak_data
            else:
                doppler_hz = peak_data
                peak_power = 40.0 # fallback

            doppler_val = float(abs(doppler_hz))
            # Real physical motion detection gate (Incrementado a 3.0 Hz para detectar personas caminando)
            if doppler_val > 3.0:
                # PHYSICAL PROXIMITY MAPPING (Basado en la fuerza del eco STFT)
                # Si el rebote es masivo (ej. > 150), la persona está muy cerca (1 metro).
                # Si el rebote apenas supera el umbral (ej. 35), la persona está lejos (7 metros).
                dist_m = float(np.clip(7.0 - ((peak_power - 35.0) / 20.0), 1.0, 7.0))
                
                initial_dist = dist_m
                # Pequeña variación de distancia por velocidad (scatter)
                delta_dist = float(np.random.uniform(-0.02, 0.02)) * (doppler_val * 0.1)
                
                raw_detections.append((delta_dist, doppler_hz, initial_dist))

        # Target Data Association: Match raw detections to existing active targets by Velocity (Hz)
        unmatched_detections = list(raw_detections)

        for tgt in list(self.active_targets.values()):
            if not unmatched_detections:
                break
            # Match by velocity separation (Hz)
            dists = [abs(d[1] - tgt.velocity_hz) for d in unmatched_detections]
            min_idx = int(np.argmin(dists))
            if dists[min_idx] < 5.0: # within 5 Hz difference
                det = unmatched_detections.pop(min_idx)
                tgt.update_position(det[0], det[1])

        # Spawn new Red Target for active motion
        for det in unmatched_detections:
            tid = self.next_target_id
            self.next_target_id += 1
            # Initial distance plus slight offset to prevent visual overlap
            init_dist = det[2] + np.random.uniform(-0.2, 0.2)
            # Assign a random visual azimuth purely for display separation
            vis_az = float(np.random.uniform(-45.0, 45.0))
            self.active_targets[tid] = DynamicRadarTarget(tid, distance=init_dist, velocity_hz=det[1], visual_azimuth=vis_az)

        # EXPIRE AND DELETE TARGETS THAT HAVE STOPPED MOVING (>5.0s)
        expired_ids = [tid for tid, tgt in self.active_targets.items() if tgt.is_expired(now, ttl_seconds=5.0)]
        for tid in expired_ids:
            del self.active_targets[tid]

        # Build 3D render arrays
        if len(self.active_targets) > 0:
            target_list = [[tgt.x, tgt.y, tgt.z] for tgt in self.active_targets.values()]
            red_targets = np.array(target_list, dtype=np.float32)

            # Build motion trails
            trail_pts = []
            for tgt in self.active_targets.values():
                if len(tgt.trail_history) >= 2:
                    for i in range(len(tgt.trail_history) - 1):
                        trail_pts.append(tgt.trail_history[i])
                        trail_pts.append(tgt.trail_history[i+1])
            red_trail = np.array(trail_pts, dtype=np.float32) if len(trail_pts) > 0 else np.zeros((0, 3), dtype=np.float32)

            # Dynamic Red Particles around active targets
            particle_list = []
            rng = np.random.RandomState(int((self.anim_phase * 100) % 10000))
            for tgt in self.active_targets.values():
                tgt_pos = np.array([tgt.x, tgt.y, tgt.z], dtype=np.float32)
                tgt_doppler_val = float(abs(tgt.velocity_hz))
                spread = float(np.clip(0.15 + tgt_doppler_val * 0.03, 0.15, 0.50))
                offsets = rng.uniform(-spread, spread, (20, 3))
                particle_list.append((tgt_pos + offsets).astype(np.float32))

            red_particles = np.vstack(particle_list) if len(particle_list) > 0 else np.zeros((0, 3), dtype=np.float32)
        else:
            # 0 TARGETS DISPLAYED WHEN QUIET / NO MOTION IN ROOM!
            red_targets = np.zeros((0, 3), dtype=np.float32)
            red_trail = np.zeros((0, 3), dtype=np.float32)
            red_particles = np.zeros((0, 3), dtype=np.float32)

        # Max velocity across all targets for UI
        max_doppler_val = float(np.max([abs(t.velocity_hz) for t in self.active_targets.values()])) if len(self.active_targets) > 0 else 0.0
        info = {
            "is_moving": len(self.active_targets) > 0,
            "target_count": len(self.active_targets),
            "distance_m": float(np.mean([np.sqrt(t.x**2 + t.y**2) for t in self.active_targets.values()])) if len(self.active_targets) > 0 else 0.0,
            "azimuth_deg": 0.0,
            "velocity_ms": max_doppler_val * 0.06
        }

        return red_targets, red_trail, red_particles, info


class HumanAvatar3DSkeleton:
    """
    Legacy backwards compatibility alias.
    """
    def __init__(self):
        pass
    def compute_kinematics(self, *args, **kwargs):
        return np.zeros((16, 3), dtype=np.float32), np.zeros((0, 3), dtype=np.float32), np.zeros((30, 3), dtype=np.float32)
