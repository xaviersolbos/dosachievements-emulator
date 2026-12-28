// SPDX-FileCopyrightText:  2026-2026 The DosArchievements project
// SPDX-License-Identifier: GPL-2.0-or-later

#ifndef DOSBOX_ACHIEVEMENTS_H
#define DOSBOX_ACHIEVEMENTS_H

#include <cstdint>

#include "hardware/input/keyboard.h"

// Shows the notifications that the DosArchievements launcher leaves in the file
// named by the DOSARCHIEVEMENTS_NOTIFY environment variable. Does nothing when
// the emulator is started without the launcher.
void ACHIEVEMENTS_Init();

// Watches for the game's cheat words, listed in the DOSARCHIEVEMENTS_CHEATS
// environment variable and separated by semicolons. When the player types one,
// it creates the file named by DOSARCHIEVEMENTS_CHEAT_FILE. The typed keys
// themselves never leave the emulator.
void ACHIEVEMENTS_NotifyKeyPressed(const KBD_KEYS key);

// Draws the current notification on top of a finished 32-bit BGRX frame
void ACHIEVEMENTS_DrawOverlay(uint32_t* pixels, const int width,
                              const int height, const int pitch_bytes);

#endif
