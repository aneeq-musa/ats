import asyncio
import os

from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool

from atsdata.tools.presentation import serialize, source_header
from atsdata.tools.schemas import INSTRUCTIONS, OPERATIONS


def create_mcp(dispatcher, consumer="local", consumer_config=None):
    labels = {name: p["label"] for name, p in dispatcher.service.config["providers"].items()}

    async def list_tools(context, params):
        return ListToolsResult(
            tools=[
                Tool(
                    name=name,
                    description=f"{name}. {INSTRUCTIONS}",
                    input_schema=model.model_json_schema(),
                )
                for name, model in OPERATIONS.items()
            ]
        )

    async def call_tool(context, params):
        from atsdata.ports.context import request_context

        actor = request_context.get()
        caller = actor.get("consumer", consumer)
        caller_config = actor.get("consumer_config", consumer_config)
        try:
            result = await asyncio.to_thread(
                dispatcher.call, params.name, params.arguments or {}, caller, caller_config
            )
            header = source_header(result, labels)
            return CallToolResult(
                content=[
                    TextContent(type="text", text=header),
                    TextContent(type="text", text=serialize(result)),
                ],
                structured_content=result,
            )
        except Exception as exc:
            code = getattr(exc, "code", type(exc).__name__)
            return CallToolResult(
                is_error=True,
                content=[
                    TextContent(
                        type="text", text=f"Sources: No provider data returned · Error: {code}"
                    )
                ],
            )

    return Server(
        "ats-data",
        version="0.1.0",
        instructions=INSTRUCTIONS,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
        get_tool_input_schema=lambda name: (
            OPERATIONS[name].model_json_schema() if name in OPERATIONS else None
        ),
    )


def main():
    from atsdata.api.app import composition

    dispatcher, auth = composition()
    # Stdio is a local process capability: use the configured consumer's environment key.
    consumer, config = auth.authenticate(os.environ.get("ATS_API_KEY", ""))
    server = create_mcp(dispatcher, consumer, config)

    async def run():
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())

    asyncio.run(run())


if __name__ == "__main__":
    main()
