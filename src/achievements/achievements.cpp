// SPDX-FileCopyrightText:  2026-2026 The DosArchievements project
// SPDX-License-Identifier: GPL-2.0-or-later

#include "achievements.h"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <memory>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

#include "gui/render/render.h"
#include "hardware/timer.h"
#include "misc/logging.h"
#include "misc/std_filesystem.h"
#include "utils/checks.h"
#include "utils/string_utils.h"

CHECK_NARROWING();

// A notification file holds the same card in two sizes, the larger one first.
// Each card is a little-endian 16-bit width and height, followed by its 32-bit
// BGRX pixels.
constexpr auto CardsPerFile  = 2;
constexpr auto MaxCardWidth  = 1024;
constexpr auto MaxCardHeight = 256;

constexpr auto PollIntervalMs = 100;
constexpr auto ShowForMs      = 5000;

static struct {
	std_fs::path file                  = {};
	std::vector<AchievementCard> cards = {};
	int ms_until_poll                  = 0;
	int64_t hide_at_ms                 = 0;

	std_fs::path cheat_file         = {};
	std::vector<std::string> cheats = {};
	std::string typed               = {};
} state = {};

using FilePtr = std::unique_ptr<FILE, int (*)(FILE*)>;

static std::optional<AchievementCard> read_card(FILE* file)
{
	uint8_t header[4] = {};
	if (fread(header, sizeof(header), 1, file) != 1) {
		return {};
	}

	AchievementCard card = {};
	card.width           = header[0] | (header[1] << 8);
	card.height          = header[2] | (header[3] << 8);

	if (card.width < 1 || card.width > MaxCardWidth || card.height < 1 ||
	    card.height > MaxCardHeight) {
		return {};
	}

	card.pixels.resize(static_cast<size_t>(card.width) *
	                   static_cast<size_t>(card.height));

	if (fread(card.pixels.data(), sizeof(uint32_t), card.pixels.size(), file) !=
	    card.pixels.size()) {
		return {};
	}
	return card;
}

static std::vector<AchievementCard> read_cards(const std_fs::path& path)
{
	const FilePtr file(fopen(path.string().c_str(), "rb"), fclose);
	if (!file) {
		return {};
	}

	std::vector<AchievementCard> cards = {};
	for (auto i = 0; i < CardsPerFile; ++i) {
		auto card = read_card(file.get());
		if (!card) {
			LOG_WARNING("ACHIEVEMENTS: Ignoring invalid notification");
			return {};
		}
		cards.push_back(std::move(*card));
	}
	return cards;
}

static void handle_tick()
{
	if (--state.ms_until_poll > 0) {
		return;
	}
	state.ms_until_poll = PollIntervalMs;

	if (!state.cards.empty()) {
		if (GetTicks() >= state.hide_at_ms) {
			state.cards.clear();
			RENDER_RequestFullRedraw();
		}
		return;
	}

	std::error_code ec = {};
	if (!std_fs::exists(state.file, ec)) {
		return;
	}
	state.cards = read_cards(state.file);
	std_fs::remove(state.file, ec);

	if (!state.cards.empty()) {
		state.hide_at_ms = GetTicks() + ShowForMs;
		RENDER_RequestFullRedraw();
	}
}

static std::optional<char> key_to_char(const KBD_KEYS key)
{
	// In the same order as the first keys of KBD_KEYS
	constexpr std::string_view Chars = "1234567890qwertyuiopasdfghjklzxcvbnm";
	static_assert(KBD_m - KBD_1 + 1 == Chars.size());

	if (key == KBD_space) {
		return ' ';
	}
	if (key >= KBD_1 && key <= KBD_m) {
		return Chars[static_cast<size_t>(key - KBD_1)];
	}
	return {};
}

bool ACHIEVEMENTS_IsKeyBlocked(const KBD_KEYS pressed_key)
{
	constexpr auto MaxTypedLength = 40;

	if (state.cheats.empty()) {
		return false;
	}

	// Some games take cheats in a text box where mistakes can be corrected
	if (pressed_key == KBD_backspace && !state.typed.empty()) {
		state.typed.pop_back();
		return false;
	}

	const auto ch = key_to_char(pressed_key);
	if (!ch) {
		return false;
	}

	const auto typed    = state.typed + *ch;
	const auto is_cheat = std::any_of(state.cheats.begin(),
	                                  state.cheats.end(),
	                                  [&](const std::string& cheat) {
		                                  return typed.ends_with(cheat);
	                                  });
	if (is_cheat) {
		// The blocked key is forgotten, so pressing it again is blocked
		// too
		const FilePtr file(fopen(state.cheat_file.string().c_str(), "wb"),
		                   fclose);
		return true;
	}

	state.typed = typed;
	if (state.typed.size() > MaxTypedLength) {
		state.typed.erase(0, 1);
	}
	return false;
}

void ACHIEVEMENTS_Init()
{
	const auto file = getenv("DOSARCHIEVEMENTS_NOTIFY");
	if (!file) {
		return;
	}
	state.file = file;
	TIMER_AddTickHandler(handle_tick);

	const auto cheats     = getenv("DOSARCHIEVEMENTS_CHEATS");
	const auto cheat_file = getenv("DOSARCHIEVEMENTS_CHEAT_FILE");
	if (cheats && cheat_file) {
		state.cheats     = split_with_empties(cheats, ';');
		state.cheat_file = cheat_file;
		std::erase(state.cheats, "");
	}
}

const AchievementCard* ACHIEVEMENTS_GetCard(const int canvas_height_px)
{
	// About the height of a 1440p window and above
	constexpr auto LargeCardMinCanvasHeightPx = 1400;

	if (state.cards.empty()) {
		return nullptr;
	}
	return (canvas_height_px >= LargeCardMinCanvasHeightPx)
	             ? &state.cards.front()
	             : &state.cards.back();
}
