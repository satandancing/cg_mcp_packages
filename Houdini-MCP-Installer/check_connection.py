"""Read-only, real MCP handshake and live connection check."""
import asyncio
import json
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def main():
    async with stdio_client(StdioServerParameters(command=sys.executable, args=['-m','fxhoudinimcp'])) as (read,write):
        async with ClientSession(read,write) as session:
            await session.initialize()
            tools = await session.list_tools()
            print('MCP handshake OK; tools:', len(tools.tools))
            result = await session.call_tool('get_houdini_connection_status', {})
            for item in result.content:
                if getattr(item,'type',None)=='text':
                    print(item.text)
                    data=json.loads(item.text)
                    if not data.get('connected'):
                        print('No live Houdini MCP session. Open Houdini and run this check again.')
                        return 2
            if result.is_error:
                return 1
            print('SUCCESS: connected to Houdini. No scene changes were made.')
            return 0

if __name__=='__main__':
    raise SystemExit(asyncio.run(main()))
