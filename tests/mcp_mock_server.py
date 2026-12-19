"""Protocol-compatible synthetic MCP server for integration testing only."""
from mcp.server.fastmcp import FastMCP
from uuid import uuid4

mcp=FastMCP("test-meko",json_response=True,stateless_http=True,log_level="WARNING")
memories=[]
@mcp.tool()
def conversation_create(agent_id:str,session_id:str,datapack_id:str,title:str)->dict:
    assert datapack_id=="test-datapack"
    return {"conversation_id":session_id}
@mcp.tool()
def memory_search(query:str,agent_id:str,conversation_id:str,datapack_id:str,limit:int)->dict:
    assert datapack_id=="test-datapack"
    return {"results":memories}
@mcp.tool()
def knowledgebase_search(query:str,agent_id:str,conversation_id:str,datapack_id:str,limit:int)->dict:
    assert datapack_id=="test-datapack"
    return {"results":[{"document_id":"demo-policy","text":"Fictional support policy."}]}
@mcp.tool()
def memory_add(text:str,agent_id:str,conversation_id:str,datapack_id:str)->dict:
    assert datapack_id=="test-datapack"
    id=str(uuid4())
    memories.append({"id":id,"memory":text,"agent_id":agent_id})
    return {"results":[{"id":id,"memory":text,"event":"ADD","actor_id":"test","role":"user"}]}
app=mcp.streamable_http_app()

