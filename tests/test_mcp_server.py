"""Exercise the actual SDK stdio handshake with fictional project data."""
import importlib.util
import sys
import tempfile
from pathlib import Path
import unittest

from test_project import linked, matrix
from dexpi_engineering.project import write

@unittest.skipUnless(importlib.util.find_spec("mcp"),"optional MCP SDK")
class MCPTests(unittest.IsolatedAsyncioTestCase):
    async def test_stdio_tools(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        with tempfile.TemporaryDirectory() as t:
            p=linked(True)
            project=Path(t)/"project.json";activation=Path(t)/"matrix.json"
            write(project,p);write(activation,matrix(p))
            args=StdioServerParameters(command=sys.executable,env={"PYTHONPATH":str(Path(__file__).resolve().parents[1]/"src")},args=["-m","dexpi_engineering.cli","mcp",str(project),"--matrix",str(activation)])
            async with stdio_client(args) as (r,w):
                async with ClientSession(r,w) as client:
                    await client.initialize()
                    tools=(await client.list_tools()).tools
                    self.assertEqual(len(tools),11)
                    self.assertTrue(all(tool.annotations.readOnlyHint for tool in tools))
                    result=await client.call_tool("get_project",{})
                    self.assertFalse(result.isError)
                    self.assertEqual(result.structuredContent["links"],1)
                    route=await client.call_tool("find_process_route",{
                        "start_sheet":"A","start_item":"SOURCE","start_port":"P",
                        "end_sheet":"B","end_item":"DESTINATION","end_port":"P",
                        "medium":"product","step_selections":[{"sequence":"FILL","step":20}]})
                    self.assertFalse(route.isError,route)
                    self.assertTrue(route.structuredContent["found"])
                    isolation=await client.call_tool("check_forbidden_connectivity",{})
                    self.assertFalse(isolation.isError)
                    self.assertEqual(isolation.structuredContent["cases"],0)
                    feedback=await client.call_tool("compare_offline_feedback",{"snapshot":{"format":"dexpi-tag-snapshot","schema_version":1,"tags":{"Simulation.Step":20}}})
                    self.assertFalse(feedback.isError)
                    self.assertEqual(feedback.structuredContent["feedback_counts"],{"missing_feedback_mapping":1})
                    invalid=await client.call_tool("get_equipment",{"sheet":"unknown"})
                    self.assertTrue(invalid.isError)
