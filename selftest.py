import asyncio
from patent_mcp_server import get_patent_info, first_independent_claim, claim_terms, define_terms_pre_priority

async def main():
    pid = "US8416804B2"
    print(await get_patent_info(pid))
    print(await first_independent_claim(pid))
    print(await claim_terms(pid))
    print(await define_terms_pre_priority(pid, max_terms=8))

asyncio.run(main())
