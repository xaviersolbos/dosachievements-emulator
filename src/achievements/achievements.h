// SPDX-FileCopyrightText:  2026-2026 The DosArchievements project
// SPDX-License-Identifier: GPL-2.0-or-later

#ifndef DOSBOX_ACHIEVEMENTS_H
#define DOSBOX_ACHIEVEMENTS_H

#include <cstdint>
#include <string>

// Called whenever the running DOS program changes
void ACHIEVEMENTS_NotifyProgramName(const std::string& segment_name);

// Draws the overlay on top of a finished 32-bit BGRX frame
void ACHIEVEMENTS_DrawOverlay(uint32_t* pixels, const int width,
                              const int height, const int pitch_bytes);

#endif
