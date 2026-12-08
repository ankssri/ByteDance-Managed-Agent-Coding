"""Developer tool: read the saved configuration of an agent, or the events of a session."""
import streamlit as st

from ma_client import ArkError, ManagedAgentsClient


def render_inspector(client: ManagedAgentsClient) -> None:
    st.caption("Look up the exact saved configuration of any agent, or every event of a session "
               "(for example to see exactly what the agent did, or to debug).")
    tab_a, tab_s = st.tabs(["Agent", "Session"])
    with tab_a:
        agent_id = st.text_input("Agent ID", placeholder="agent-…", key="insp_agent")
        if st.button("Inspect agent", disabled=not agent_id.strip()):
            try:
                st.json(client.get_agent(agent_id.strip()))
                sessions = client.list_agent_sessions(agent_id.strip())
                st.markdown(f"**Sessions of this agent:** {len(sessions)}")
                for s in sessions:
                    st.code(f"{s.get('id')}  ·  {s.get('status')}  ·  {s.get('title', '')}", language=None)
            except ArkError as e:
                st.error(f"HTTP {e.status}: {e.message}")
            except Exception as e:  # network / TLS problems
                st.error(f"Error ({type(e).__name__}): {str(e)[:200]}. If this is a network/TLS error, check your VPN and retry.")
    with tab_s:
        sid = st.text_input("Session ID", placeholder="sesn-…", key="insp_session")
        types = st.text_input("Only these event types (comma-separated, optional)",
                              placeholder="agent.tool_use, agent.tool_result", key="insp_types")
        if st.button("Inspect session", disabled=not sid.strip()):
            try:
                st.markdown("**Session**")
                st.json(client.get_session(sid.strip()), expanded=False)
                tasks = client.list_tasks(sid.strip())
                st.markdown(f"**Background tasks:** {len(tasks)}")
                for t in tasks:
                    with st.expander(f"{t.get('tool', {}).get('name', '?')} · {t.get('state')} · {t.get('task_id')}"):
                        st.json(client.get_task(sid.strip(), t["task_id"]))
                wanted = {x.strip() for x in types.split(",") if x.strip()}
                events = [e for e in client.iter_events(sid.strip()) if not wanted or e.get("type") in wanted]
                st.markdown(f"**Events:** {len(events)}")
                for e in events:
                    with st.expander(e.get("type", "?")):
                        st.json(e)
            except ArkError as e:
                st.error(f"HTTP {e.status}: {e.message}")
            except Exception as e:  # network / TLS problems
                st.error(f"Error ({type(e).__name__}): {str(e)[:200]}. If this is a network/TLS error, check your VPN and retry.")
