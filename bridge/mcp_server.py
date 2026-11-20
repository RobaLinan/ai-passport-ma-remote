"""MCP server exposing the bridge playback logic to Home Assistant agents.

Runs alongside bridge.py as a separate process. The conversation agent names the
media and optionally the player; this server reuses Bridge.execute_intent for
search, provider fallback, player selection and playback.

Requires only MA_TOKEN/MA_TOKEN_FILE. DeepSeek and STT are not used here.
"""

import logging
import os
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from bridge import Bridge

log = logging.getLogger("mcp")

MCP_PORT = int(os.environ.get("MCP_PORT", "8097"))

bridge: Bridge | None = None


@asynccontextmanager
async def lifespan(_server: MCPServer):
    global bridge
    bridge = Bridge(playback_only=True)
    await bridge.start()
    log.info("playback bridge ready")
    try:
        yield
    finally:
        await bridge.stop()
        bridge = None


mcp = MCPServer(
    "music-assistant-bridge",
    lifespan=lifespan,
    log_level=os.environ.get("LOG_LEVEL", "INFO").upper(),
)


def get_bridge() -> Bridge:
    if bridge is None:
        raise RuntimeError("bridge is not initialized")
    return bridge


def result_text(result: dict) -> str:
    if result.get("display"):
        return str(result["display"])
    if result.get("error"):
        return f"播放失败：{result['error']}"
    return "已发送播放请求" if result.get("ok") else "播放失败"


MediaType = Literal["artist", "album", "track", "genre", "playlist"]


@mcp.tool()
async def play_music(
    media_type: Annotated[
        MediaType,
        Field(
            description=(
                "artist: singer/band, or '<artist>的歌/音乐/热门'; "
                "album: user explicitly said 专辑 and named it; "
                "track: a specific song; "
                "genre: music genre, use MA English names (Rock, Jazz, Blues, Pop, ...); "
                "playlist: 歌单/收藏/最近播放/氛围词 or a built-in playlist name"
            )
        ),
    ],
    queries: Annotated[
        list[str],
        Field(
            description=(
                "1-3 candidate names in priority order. For foreign artists or "
                "songs put the original English name first and the Chinese "
                "translation last, e.g. 老鹰乐队 -> [\"Eagles\", \"The Eagles\", "
                "\"老鹰乐队\"]. Drop generic words like 的歌/歌曲/歌单/音乐/专辑. "
                "For track+artist, keep the artist out of queries."
            ),
            min_length=1,
            max_length=3,
        ),
    ],
    artist: Annotated[
        str | None,
        Field(
            description=(
                "Only for media_type track/album: the artist to disambiguate. "
                "Keep Chinese artist names as-is; omit if unknown."
            )
        ),
    ] = None,
    shuffle: Annotated[
        bool,
        Field(
            description=(
                "True only when the user asked to shuffle (随机/打乱). "
                "Ignored for track and genre."
            )
        ),
    ] = False,
    player: Annotated[
        str | None,
        Field(
            description=(
                "Music Assistant player or group name named by the user, "
                "e.g. 客厅 or 书房. Omit to use the current/auto player."
            )
        ),
    ] = None,
) -> str:
    """Play an artist, album, track, genre, or playlist on Music Assistant."""
    intent = {
        "intent": "play_media",
        "media_type": media_type,
        "queries": queries,
        "artist": artist,
        "shuffle": shuffle,
        "player": player,
    }
    try:
        result = await get_bridge().execute_intent(intent)
    except Exception as exc:  # noqa: BLE001
        log.warning("play_music failed: %s", exc)
        return f"播放失败：{exc}"
    return result_text(result)


@mcp.tool()
async def play_random(
    player: Annotated[
        str | None,
        Field(
            description=(
                "Music Assistant player or group name named by the user. "
                "Omit to use the current/auto player."
            )
        ),
    ] = None,
) -> str:
    """Play a random recently played track from the Music Assistant library."""
    intent = {"intent": "play_random", "player": player}
    try:
        result = await get_bridge().execute_intent(intent)
    except Exception as exc:  # noqa: BLE001
        log.warning("play_random failed: %s", exc)
        return f"播放失败：{exc}"
    return result_text(result)


def main():
    log.info("MCP server listening on http://0.0.0.0:%d/mcp", MCP_PORT)
    mcp.run(
        transport="streamable-http",
        host="0.0.0.0",
        port=MCP_PORT,
        streamable_http_path="/mcp",
    )


if __name__ == "__main__":
    main()