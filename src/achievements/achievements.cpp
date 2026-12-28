// SPDX-FileCopyrightText:  2026-2026 The DosArchievements project
// SPDX-License-Identifier: GPL-2.0-or-later

#include "achievements.h"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <memory>
#include <optional>
#include <vector>

#include "gui/render/render.h"
#include "hardware/timer.h"
#include "misc/logging.h"
#include "misc/std_filesystem.h"
#include "utils/checks.h"

CHECK_NARROWING();

// A notification file holds the same card in two sizes, the larger one first.
// Each card is a little-endian 16-bit width and height, followed by its 32-bit
// BGRX pixels.
struct Card {
	int width                    = 0;
	int height                   = 0;
	std::vector<uint32_t> pixels = {};
};

constexpr auto CardsPerFile  = 2;
constexpr auto MaxCardWidth  = 640;
constexpr auto MaxCardHeight = 200;

constexpr auto PollIntervalMs = 100;
constexpr auto ShowForMs      = 5000;

static struct {
	std_fs::path file       = {};
	std::vector<Card> cards = {};
	int ms_until_poll       = 0;
	int64_t hide_at_ms      = 0;
} state = {};

using FilePtr = std::unique_ptr<FILE, int (*)(FILE*)>;

static std::optional<Card> read_card(FILE* file)
{
	uint8_t header[4] = {};
	if (fread(header, sizeof(header), 1, file) != 1) {
		return {};
	}

	Card card   = {};
	card.width  = header[0] | (header[1] << 8);
	card.height = header[2] | (header[3] << 8);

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

static std::vector<Card> read_cards(const std_fs::path& path)
{
	const FilePtr file(fopen(path.string().c_str(), "rb"), fclose);
	if (!file) {
		return {};
	}

	std::vector<Card> cards = {};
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

void ACHIEVEMENTS_Init()
{
	const auto file = getenv("DOSARCHIEVEMENTS_NOTIFY");
	if (!file) {
		return;
	}
	state.file = file;
	TIMER_AddTickHandler(handle_tick);
}

void ACHIEVEMENTS_DrawOverlay(uint32_t* pixels, const int width,
                              const int height, const int pitch_bytes)
{
	constexpr auto Margin = 6;

	if (state.cards.empty()) {
		return;
	}

	// Low-resolution modes get the smaller card
	const auto& large = state.cards.front();
	const auto& card  = (large.width <= width * 2 / 3) ? large
	                                                   : state.cards.back();

	if (card.width + Margin > width || card.height + Margin > height) {
		return;
	}

	const auto pitch_pixels = pitch_bytes / static_cast<int>(sizeof(uint32_t));

	auto src = card.pixels.data();
	auto dest = pixels + Margin * pitch_pixels + (width - Margin - card.width);

	for (auto y = 0; y < card.height; ++y) {
		std::copy_n(src, card.width, dest);
		src += card.width;
		dest += pitch_pixels;
	}
}
