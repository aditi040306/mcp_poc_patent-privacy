import asyncio
from patent_mcp_server import set_active_patent, define_term

async def main():
    # STEP 1: set a patent and its priority
    res = await set_active_patent("US8416804B2", priority_override="2002-07-15")
    print(res)

    # STEP 2: ask for definition
    res2 = await define_term("user interface")
    print(res2)

asyncio.run(main())
