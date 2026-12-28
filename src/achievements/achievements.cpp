// SPDX-FileCopyrightText:  2026-2026 The DosArchievements project
// SPDX-License-Identifier: GPL-2.0-or-later

#include "achievements.h"

#include <array>
#include <optional>

#include "gui/render/render.h"
#include "hardware/memory.h"
#include "hardware/timer.h"
#include "ints/int10.h"
#include "misc/logging.h"
#include "utils/checks.h"

CHECK_NARROWING();

struct Variable {
	const char* name = "";
	PhysPt address   = 0;
	int num_bytes    = 0;
};

struct Game {
	const char* segment_name          = "";
	std::array<Variable, 3> variables = {};
};

// First milestone: a single built-in game. The addresses come from DOSBox ECE
// r4230 and have to be confirmed for this emulator.
constexpr Game Warcraft2 = {"WAR2",
                            {{{"or", 0x267928, 4},
                              {"fusta", 0x267920, 4},
                              {"en partida", 0x2672df, 1}}}};

constexpr auto PollIntervalMs = 100;

static struct {
	bool is_game_running = false;
	int ms_until_poll    = 0;
	std::string text     = {};
} state = {};

static std::optional<uint32_t> read_variable(const Variable& variable)
{
	const auto memory_size = static_cast<PhysPt>(MEM_TotalPages()) * MemPageSize;

	if (variable.address + sizeof(uint32_t) > memory_size) {
		return {};
	}
	return variable.num_bytes == 1 ? phys_readb(variable.address)
	                               : phys_readd(variable.address);
}

static void set_text(const std::string& text)
{
	if (text != state.text) {
		state.text = text;
		RENDER_RequestFullRedraw();
	}
}

static void handle_tick()
{
	if (!state.is_game_running || --state.ms_until_poll > 0) {
		return;
	}
	state.ms_until_poll = PollIntervalMs;

	std::string text = {};
	for (const auto& variable : Warcraft2.variables) {
		const auto value = read_variable(variable);

		text += std::string(" ") + variable.name + ": " +
		        (value ? std::to_string(*value) : "?") + " ";
	}
	set_text(text);
}

void ACHIEVEMENTS_NotifyProgramName(const std::string& segment_name)
{
	static bool is_tick_handler_added = false;
	if (!is_tick_handler_added) {
		TIMER_AddTickHandler(handle_tick);
		is_tick_handler_added = true;
	}

	const auto is_game = (segment_name == Warcraft2.segment_name);
	if (is_game == state.is_game_running) {
		return;
	}
	state.is_game_running = is_game;

	if (is_game) {
		LOG_MSG("ACHIEVEMENTS: Recognised game '%s'", segment_name.c_str());
	} else {
		set_text("");
	}
}

void ACHIEVEMENTS_DrawOverlay(uint32_t* pixels, const int width,
                              const int height, const int pitch_bytes)
{
	constexpr auto CharWidth  = 8;
	constexpr auto CharHeight = 16;

	constexpr uint32_t TextColour       = 0xffff55;
	constexpr uint32_t BackgroundColour = 0x0000aa;

	if (height < CharHeight) {
		return;
	}

	const auto pitch_pixels = pitch_bytes / static_cast<int>(sizeof(uint32_t));

	auto cell = pixels + (height - CharHeight) * pitch_pixels;
	auto x    = 0;

	for (const auto ch : state.text) {
		if (x + CharWidth > width) {
			break;
		}
		const auto glyph = &int10_font_16[static_cast<uint8_t>(ch) * CharHeight];

		for (auto row = 0; row < CharHeight; ++row) {
			for (auto col = 0; col < CharWidth; ++col) {
				const auto is_set = (glyph[row] & (0x80 >> col)) != 0;

				cell[row * pitch_pixels + col] = is_set ? TextColour
				                                        : BackgroundColour;
			}
		}
		cell += CharWidth;
		x += CharWidth;
	}
}
