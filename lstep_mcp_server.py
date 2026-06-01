"""
Lステップ(lineml API) ⇄ Claude 連携用 リモートMCPサーバー
==========================================================

api.lineml.jp の実際のエンドポイントに合わせた構成です。
「Claude から、友だち・トーク履歴・タグ件数を“見る”」ための読み取り中心ツールです。

■ 仕組み
    claude.ai ──(MCP / Streamable HTTP)──> このサーバー ──(REST API)──> api.lineml.jp

■ 認証（重要）
    全リクエストにアクセストークンが必要。Authorization: Bearer <token> で送る。
    トークンは「管理画面 > API連携 > 認証タブ」で発行したものを、
    環境変数 LSTEP_API_TOKEN に入れて使う（コードやチャットに直書きしない）。

■ レートリミット
    アカウントごとに 10リクエスト/秒。月間上限はプランに準拠。
    429 が返ったら少し待って再試行する設計が安全。

■ セットアップ
    pip install "mcp[cli]" httpx
    環境変数:
        LSTEP_API_TOKEN ... 認証タブで発行したアクセストークン
        PORT            ... 待ち受けポート（多くのホスティングが自動で渡す）

■ ローカル起動
    python lstep_mcp_server.py   →  http://localhost:8000/mcp で待ち受け

■ 公開 → claude.ai 登録
    Cloudflare / Render / Railway / Google Cloud Run 等にデプロイし公開HTTPS URLを取得
    → claude.ai：設定 > コネクタ > カスタムコネクタを追加 > その /mcp URL を貼る

■ セキュリティ
    このサーバーURLを知る人はあなたの友だち情報を読めてしまう。URLは非公開に。
    可能なら OAuth で保護（claude.ai の「詳細設定」で Client ID/Secret 指定可）。
    本ファイルは“読み取り専用”。タグ付与/解除などの書き込みは意図的に入れていない。
"""

import os
import httpx
from mcp.server.fastmcp import FastMCP

API_BASE = os.environ.get("LSTEP_API_BASE", "https://api.lineml.jp")
API_TOKEN = os.environ.get("LSTEP_API_TOKEN", "")

mcp = FastMCP("lstep", host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=API_BASE,
        headers={"Authorization": f"Bearer {API_TOKEN}"},
        timeout=30.0,
    )


@mcp.tool()
async def get_friends(
    name: str | None = None,
    full_name: str | None = None,
    include_tags: list[int] | None = None,
    created_at_from: str | None = None,
    created_at_to: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
) -> dict:
    """友だちを検索・一覧取得する。
    name=友だち名の部分一致, full_name=本名の部分一致,
    include_tags=絞り込むタグIDの配列, created_at_from/to=登録日時(ISO8601),
    limit=取得件数(1-1000), cursor=次ページ用カーソル。
    """
    params: dict = {"limit": limit}
    if name:
        params["name"] = name
    if full_name:
        params["full_name"] = full_name
    if include_tags:
        params["include_tags"] = include_tags
    if created_at_from:
        params["created_at_from"] = created_at_from
    if created_at_to:
        params["created_at_to"] = created_at_to
    if cursor:
        params["cursor"] = cursor
    async with _client() as c:
        r = await c.get("/v2/api/friends", params=params)
        r.raise_for_status()
        return r.json()


@mcp.tool()
async def get_talk_history(
    friend_id: str | None = None,
    direction: str | None = None,
    is_unconfirmed: bool | None = None,
    sent_at_from: str | None = None,
    sent_at_to: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
) -> dict:
    """トーク履歴を取得する。
    friend_id=友だちIDまたはUIDで絞り込み, direction=inbound/outbound/system,
    is_unconfirmed=Trueで未読のみ, sent_at_from/to=送信日時の範囲(ISO8601),
    limit=取得件数(1-1000)。
    """
    params: dict = {"limit": limit}
    if friend_id:
        params["friend_id"] = friend_id
    if direction:
        params["direction"] = direction
    if is_unconfirmed is not None:
        params["is_unconfirmed"] = is_unconfirmed
    if sent_at_from:
        params["sent_at_from"] = sent_at_from
    if sent_at_to:
        params["sent_at_to"] = sent_at_to
    if cursor:
        params["cursor"] = cursor
    async with _client() as c:
        r = await c.get("/v2/api/messages", params=params)
        r.raise_for_status()
        return r.json()


@mcp.tool()
async def list_tags(
    folder_id: int | None = None,
    limit: int = 100,
    cursor: str | None = None,
) -> dict:
    """タグ一覧を取得する（タグIDと名前の確認用）。
    フォーム回答/予約/ステップ反応などを“件数チェック”したいとき、
    まずここで対象タグのID（id）を調べる。
    """
    params: dict = {"limit": limit}
    if folder_id is not None:
        params["folder_id"] = folder_id
    if cursor:
        params["cursor"] = cursor
    async with _client() as c:
        r = await c.get("/v2/api/tags", params=params)
        r.raise_for_status()
        return r.json()


@mcp.tool()
async def get_tag_friends(
    tag_id: int,
    limit: int = 50,
    cursor: str | None = None,
) -> dict:
    """指定タグが付与されている友だちの一覧を取得する。
    「フォーム回答済みタグ」「予約済みタグ」「ステップ○通目反応タグ」などを
    Lステップ側で付けておけば、このタグの友だち一覧＝件数チェックに使える。
    """
    params: dict = {"limit": limit}
    if cursor:
        params["cursor"] = cursor
    async with _client() as c:
        r = await c.get(f"/v2/api/tags/{tag_id}/friends", params=params)
        r.raise_for_status()
        return r.json()


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
