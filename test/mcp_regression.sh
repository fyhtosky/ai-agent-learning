#!/usr/bin/env bash
# MCP 回归网（W3-D1）：7 条消息进 → 6 行响应，逐条内容级断言。
# 用法：bash test/mcp_regression.sh   （全绿退出码 0，任何断言失败退出码 1）
set -u
cd "$(dirname "$0")/.."

OUT=$(uv run python -m minagent.mcp_server < test/mcp_msgs.txt 2>/dev/null)
CODE=$?
FAIL=0

assert() { # $1=描述  $2=grep 模式
  if echo "$OUT" | grep -q "$2"; then
    echo "✅ $1"
  else
    echo "❌ $1（未匹配到：$2）"
    FAIL=1
  fi
}

assert "id=1 握手应答含 serverInfo"     '"id":1.*serverInfo'
assert "id=2 未知方法回 -32601"         '"id":2.*-32601'
assert "id=3 工具清单非空(含read_file)" '"id":3.*read_file'
assert "id=3 用 MCP 字段名 inputSchema" '"id":3.*inputSchema'
assert "id=4 读到真实文件内容"          '"id":4.*"isError":false'
assert "id=4 内容非错误占位"            '"id":4.*MiniAgent'
assert "id=5 未知工具回 -32602"         '"id":5.*-32602'
assert "id=6 工具报错文本回传"          '"id":6.*文件不存在'

N_LINES=$(echo "$OUT" | grep -c '"id"')
if [ "$N_LINES" -eq 6 ]; then echo "✅ 响应行数 = 6"; else echo "❌ 响应行数 = ${N_LINES} (应 6)"; FAIL=1; fi

if [ "$CODE" -eq 0 ]; then echo "✅ 进程退出码 0"; else echo "❌ 进程退出码 $CODE"; FAIL=1; fi

if [ "$FAIL" -eq 0 ]; then
  echo "——— 回归网全绿 ———"
else
  echo "——— 回归网有红灯，禁止放行 ———"
fi
exit $FAIL
