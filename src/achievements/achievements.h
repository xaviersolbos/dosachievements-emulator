// SPDX-FileCopyrightText:  2026-2026 The DosArchievements project
// SPDX-License-Identifier: GPL-2.0-or-later

#ifndef DOSBOX_ACHIEVEMENTS_H
#define DOSBOX_ACHIEVEMENTS_H

#include <cstdint>

// Shows the notifications that the DosArchievements launcher leaves in the file
// named by the DOSARCHIEVEMENTS_NOTIFY environment variable. Does nothing when
// the emulator is started without the launcher.
void ACHIEVEMENTS_Init();

// Draws the current notification on top of a finished 32-bit BGRX frame
void ACHIEVEMENTS_DrawOverlay(uint32_t* pixels, const int width,
                              const int height, const int pitch_bytes);

#endif
