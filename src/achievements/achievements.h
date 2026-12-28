// SPDX-FileCopyrightText:  2026-2026 The DosArchievements project
// SPDX-License-Identifier: GPL-2.0-or-later

#ifndef DOSBOX_ACHIEVEMENTS_H
#define DOSBOX_ACHIEVEMENTS_H

#include <cstdint>
#include <vector>

#include "hardware/input/keyboard.h"

struct AchievementCard {
	int width  = 0;
	int height = 0;

	// 32-bit BGRX
	std::vector<uint32_t> pixels = {};
};

// Shows the notifications that the DosArchievements launcher leaves in the file
// named by the DOSARCHIEVEMENTS_NOTIFY environment variable. Does nothing when
// the emulator is started without the launcher.
void ACHIEVEMENTS_Init();

// Keeps the game's cheat words from reaching the game. They are listed in the
// DOSARCHIEVEMENTS_CHEATS environment variable, separated by semicolons.
//
// Returns true if the key would complete one of them and must not be passed on.
// It then also creates the file named by DOSARCHIEVEMENTS_CHEAT_FILE, so that
// the launcher can tell the player. The typed keys never leave the emulator.
bool ACHIEVEMENTS_IsKeyBlocked(const KBD_KEYS pressed_key);

// The notification to show in the top right corner of the window, or nullptr if
// there is none. It must be drawn at its own size, in window pixels.
const AchievementCard* ACHIEVEMENTS_GetCard(const int canvas_height_px);

// Distance from the notification to the edges of the window
constexpr auto AchievementCardMarginPx = 16;

#endif
