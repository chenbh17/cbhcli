"""主应用 - CBHCLIApp"""
import os
import sys
import json
import time
import threading
from pathlib import Path
from typing import Optional

from cbhcli_pkg.core.input_box import ChatInputBox

from cbhcli_pkg.config.global_config import GlobalConfig
from cbhcli_pkg.core.agent import AgentManager, AgentConfig, AgentPersona
from cbhcli_pkg.core.session import Session, Message, ContextWindow
from cbhcli_pkg.core.session_history import SessionHistoryManager
from cbhcli_pkg.core.model import LLMClient
from cbhcli_pkg.core.subagent import SubAgentScheduler
from cbhcli_pkg.core.tool_executor import ToolExecutor
from cbhcli_pkg.core.ai_handler import AIHandler
from cbhcli_pkg.core.mcp_manager import MCPManager
from cbhcli_pkg.core.permissions import PermissionEngine, MODE_META
from cbhcli_pkg.core.hooks import HookManager
from cbhcli_pkg.core.checkpoint import CheckpointManager
from cbhcli_pkg.core.tracer import Tracer
from cbhcli_pkg.core.constants import (
    C_RESET, C_DIM, C_USER_BG, C_USER_FG, C_AI_HINT, C_SEP,
    DEFAULT_CONTEXT_LIMIT, DEFAULT_COMPRESSION_RATIO
)
from cbhcli_pkg.core.errors import ModelNotConfiguredError

from cbhcli_pkg.tools.registry import ToolRegistry
from cbhcli_pkg.tools.terminal import TerminalTool
from cbhcli_pkg.tools.file_read import ReadTool
from cbhcli_pkg.tools.file_write import WriteTool
from cbhcli_pkg.tools.file_edit import EditTool
from cbhcli_pkg.tools.memory_search import MemorySearchTool
from cbhcli_pkg.tools.knowledge_base import KnowledgeBaseTool
from cbhcli_pkg.tools.python_tool import PythonTool, remove_python_session
from cbhcli_pkg.tools.skills_create import SkillsCreateTool
from cbhcli_pkg.tools.delegate_task import DelegateTaskTool
from cbhcli_pkg.tools.grep import GrepTool
from cbhcli_pkg.tools.glob_tool import GlobTool
from cbhcli_pkg.tools.ask_user import AskUserQuestionTool
from cbhcli_pkg.tools.todo import TodoTool
from cbhcli_pkg.tools.image import ImageTool
from cbhcli_pkg.tools.process import ProcessTool
from cbhcli_pkg.tools.kill_process import KillProcessTool
from cbhcli_pkg.tools.qqbot_send import QQBotSendTool

# QQ Bot 服务
from cbhcli_pkg.qqbot.qqbot_service import QQBotService

# cbhpacks 数据科学工具
from cbhcli_pkg.tools.cbhpacks_bins import BinsModelTool
from cbhcli_pkg.tools.cbhpacks_training import BinaryModelTool, UnsModelTool, LinearModelTool
from cbhcli_pkg.tools.cbhpacks_select import ColsSelectTool, ColsSelectJsTool
from cbhcli_pkg.tools.cbhpacks_encode import ColsEncodeTool
from cbhcli_pkg.tools.cbhpacks_preprocess import ColsOperateTool, DescDfTool, DescColTool
from cbhcli_pkg.tools.cbhpacks_sql import ConSqlTool
from cbhcli_pkg.tools.cbhpacks_linux import ConLinuxTool
from cbhcli_pkg.tools.cbhpacks_data import GetRandomDataTool
from cbhcli_pkg.tools.cbhpacks_harness import CbhpacksHarnessTool

from cbhcli_pkg.context.token_counter import get_token_counter
from cbhcli_pkg.context.compressor import ContextCompressor

from cbhcli_pkg.vector.store import VectorStore
from cbhcli_pkg.vector.indexer import MemoryIndexer

from cbhcli_pkg.core.embedding_client import EmbeddingClient
from cbhcli_pkg.core.rerank_client import RerankClient
from cbhcli_pkg.core.skill_manager import SkillManager

from cbhcli_pkg.commands.parser import SlashCommandParser, SlashCommand
from cbhcli_pkg.commands.agent_cmd import register_agent_commands
from cbhcli_pkg.commands.session_cmd import register_session_commands
from cbhcli_pkg.commands.model_cmd import register_model_commands
from cbhcli_pkg.commands.kb_cmd import register_kb_commands
from cbhcli_pkg.commands.embedding_cmd import register_embedding_commands
from cbhcli_pkg.commands.mcp_cmd import register_mcp_commands
from cbhcli_pkg.commands.skills_cmd import register_skills_commands
from cbhcli_pkg.commands.tools_cmd import register_tools_commands
from cbhcli_pkg.commands.qqbot_cmd import register_qqbot_commands
from cbhcli_pkg.commands.fallback_cmd import register_fallback_commands
from cbhcli_pkg.commands.harness_cmd import register_harness_commands
from cbhcli_pkg.commands.chain_cmd import register_chain_commands
from cbhcli_pkg.commands.auth_cmd import register_auth_commands


class SlashCommandHelper:
    """斜杠命令补全数据计算（不依赖 prompt_toolkit Completer）
    
    返回 [(display, description, full_command), ...] 列表
    """
    
    SUBCOMMANDS = {
        'agent': [
            ('add', '创建新Agent'),
            ('list', '列出所有Agent'),
            ('use', '切换到指定Agent'),
            ('rm', '删除Agent'),
        ],
        'model': [
            ('add', '添加新模型'),
            ('list', '列出所有模型'),
            ('use', '使用指定模型'),
            ('rm', '删除模型'),
            ('info', '查看当前模型信息'),
            ('config', '修改模型参数'),
            ('embedding', '配置嵌入模型'),
            ('rerank', '配置重排序模型'),
        ],
        'model embedding': [
            ('add', '添加嵌入模型'),
            ('info', '查看当前嵌入模型'),
            ('rm', '删除嵌入模型'),
        ],
        'model rerank': [
            ('add', '添加重排序模型'),
            ('info', '查看当前重排序模型'),
            ('rm', '删除重排序模型'),
        ],
        'kb': [
            ('add', '添加文件到知识库'),
            ('list', '列出知识库文件'),
            ('rm', '从知识库删除文件'),
            ('reindex', '重新索引知识库'),
            ('status', '查看知识库状态'),
        ],
        'mcp': [
            ('add', '添加MCP服务器'),
            ('list', '列出所有MCP服务器'),
            ('rm', '移除MCP服务器'),
            ('refresh', '刷新MCP服务器'),
            ('tools', '查看服务器工具列表'),
            ('on', '启用MCP工具'),
            ('off', '禁用MCP工具'),
        ],
        'embedding': [
            ('index', '索引当前Agent工作空间'),
            ('status', '查看索引状态'),
            ('clear', '清除索引'),
            ('reindex', '重新索引'),
        ],
        'skills': [
            ('list', '列出所有已注册技能'),
            ('add', '创建技能'),
            ('use', '选择激活技能'),
            ('off', '取消激活技能'),
            ('rm', '删除技能'),
        ],
        'tools': [
            ('list', '查看所有工具状态'),
            ('on', '开启工具（交互式多选）'),
            ('off', '关闭工具（交互式多选）'),
        ],
        'qqbot': [
            ('add', '添加 QQ Bot'),
            ('list', '列出所有 QQ Bot'),
            ('start', '启动 QQ Bot'),
            ('stop', '停止 QQ Bot'),
            ('restart', '重启 QQ Bot'),
            ('status', '查看 Bot 状态'),
            ('rm', '删除 QQ Bot'),
            ('config', '修改 Bot 配置'),
        ],
        'fallback': [
            ('add', '添加备用模型'),
            ('list', '查看备用模型配置'),
            ('rm', '移除备用模型'),
            ('reorder', '重新排序备用模型'),
            ('clear', '清空备用模型列表'),
        ],
        'fallback add': [
            ('main', '添加主模型备用'),
            ('vision', '添加视觉模型备用'),
        ],
        'fallback rm': [
            ('main', '移除主模型备用'),
            ('vision', '移除视觉模型备用'),
        ],
        'fallback reorder': [
            ('main', '重排主模型备用'),
            ('vision', '重排视觉模型备用'),
        ],
        'fallback clear': [
            ('main', '清空主模型备用'),
            ('vision', '清空视觉模型备用'),
        ],
        'mode': [
            ('readonly', '只读模式：AI 只能查看不能修改'),
            ('standard', '标准模式：危险操作逐个确认（默认）'),
            ('auto', '自动模式：工作区内写操作自动放行'),
            ('yolo', '最高权限：全部直接执行零确认'),
            ('list', '查看当前模式与所有模式说明'),
        ],
        'permissions': [
            ('list', '查看权限规则'),
            ('add', '添加规则: /permissions add <allow|ask|deny> <规则>'),
            ('rm', '删除规则: /permissions rm <allow|ask|deny> <规则>'),
        ],
        'hooks': [
            ('list', '查看已配置钩子'),
            ('reload', '重新加载 hooks.json'),
            ('test', '测试触发钩子: /hooks test <事件名>'),
        ],
        'undo': [
            ('list', '查看可回滚的文件备份'),
        ],
        'chain': [
            ('list', '列出所有链条'),
            ('add', '创建新链条'),
            ('rm', '删除链条'),
            ('use', '激活链条'),
            ('off', '取消链条绑定'),
            ('show', '查看链条详情'),
            ('config', '编辑链条配置'),
            ('rename', '重命名链条'),
        ],
    }
    
    def __init__(self, command_parser):
        self.command_parser = command_parser
    
    def compute(self, text):
        """计算补全列表
        
        Args:
            text: 当前输入文本
            
        Returns:
            [(display, description, full_command), ...]
        """
        if not text.startswith('/'):
            return []
        
        after_slash = text[1:]
        parts = after_slash.split()
        trailing_space = after_slash.endswith(' ')
        commands = self.command_parser.get_all_commands()
        results = []
        
        # 阶段1：正在输入主命令
        if not parts or (len(parts) == 1 and not trailing_space):
            prefix = after_slash.lower()
            for name in sorted(commands):
                if name.startswith(prefix):
                    cmd = commands[name]
                    results.append((f'/{name}', cmd.description, f'/{name}'))
                    if name == prefix and name in self.SUBCOMMANDS:
                        for sn, sd in self.SUBCOMMANDS[name]:
                            results.append((f'  {sn}', sd, f'/{name} {sn}'))
            return results
        
        main_cmd = parts[0].lower()
        
        # 阶段2：主命令后空格，显示一级子命令
        if len(parts) == 1 and trailing_space:
            if main_cmd in self.SUBCOMMANDS:
                for sn, sd in self.SUBCOMMANDS[main_cmd]:
                    results.append((sn, sd, f'/{main_cmd} {sn}'))
            return results
        
        # 阶段3：正在输入一级子命令
        if len(parts) == 2 and not trailing_space:
            sub_prefix = parts[1].lower()
            if main_cmd in self.SUBCOMMANDS:
                for sn, sd in self.SUBCOMMANDS[main_cmd]:
                    if sn.startswith(sub_prefix):
                        results.append((sn, sd, f'/{main_cmd} {sn}'))
                        two_key = f'{main_cmd} {sn}'
                        if sn == sub_prefix and two_key in self.SUBCOMMANDS:
                            for s3n, s3d in self.SUBCOMMANDS[two_key]:
                                results.append((f'  {s3n}', s3d, f'/{main_cmd} {sn} {s3n}'))
            return results
        
        # 阶段4：一级子命令后空格，显示三级子命令
        if len(parts) == 2 and trailing_space:
            two_key = f'{main_cmd} {parts[1].lower()}'
            if two_key in self.SUBCOMMANDS:
                for sn, sd in self.SUBCOMMANDS[two_key]:
                    results.append((sn, sd, f'/{main_cmd} {parts[1]} {sn}'))
            return results
        
        # 阶段5：正在输入三级子命令
        if len(parts) == 3 and not trailing_space:
            two_key = f'{main_cmd} {parts[1].lower()}'
            if two_key in self.SUBCOMMANDS:
                sub_prefix = parts[2].lower()
                for sn, sd in self.SUBCOMMANDS[two_key]:
                    if sn.startswith(sub_prefix):
                        results.append((sn, sd, f'/{main_cmd} {parts[1]} {sn}'))
            return results
        
        return []


class CBHCLIApp:
    """CBHCLI主应用
    
    负责：
    - 应用初始化和配置
    - Agent管理
    - 用户交互循环
    - 命令路由
    """
    
    def __init__(self):
        """初始化应用"""
        # 全屏模式（P4）运行时状态
        self._fs_ui = None
        self._current_ai_handler = None
        self._init_config()
        self._init_tools()
        self._init_vector_store()
        self._init_commands()
        self._init_ui()
        self._init_agent()

        # v5.3.1（QQ并发修复）：会话互斥锁——CLI 主线程与 QQ Bot 回调线程
        # 共享同一会话 (app.session)，必须串行处理 AI 请求，防止两路同时
        # 写 session.messages 导致消息序列交错损坏（API 400）。
        #   CLI 端：acquire() 无限等待，Ctrl+C → 请求中断 QQ 任务后继续等
        #   QQ 端：acquire(timeout=150)，超时回复"有 CLI 任务处理中"
        self._session_lock = threading.Lock()
        # QQ 任务中断事件：CLI 端 Ctrl+C 时置位，QQ 回调线程的 AIHandler
        # 在流式读取/工具循环中检测到即抛 KeyboardInterrupt 立即中止；
        # 每次 QQ 任务开始时清零（中断只作用于当前正在运行的任务）
        self._qq_interrupt = threading.Event()
        # 当前 QQ 任务运行的回调线程（None=无 QQ 任务）
        self._qq_active_thread: Optional[threading.Thread] = None
        # ── v5.4.0+（QQ消息调度：同人中断替换 / 异人FIFO排队）──
        # 当前 QQ 任务的发送者标识 (author_id, message_type)
        self._qq_task_owner: Optional[tuple] = None
        # 中断原因（"cli"=CLI Ctrl+C / "superseded"=同人新消息接管），
        # QQ 回调据此决定是否给 QQ 侧回发中断提示
        # （superseded 时静默——新消息的回复即将发出，避免刷屏误导）
        self._qq_interrupt_reason: Optional[str] = None
        # 等锁 FIFO 队列 [(ticket, sender_key), ...]（先到先得，防乱序）
        self._qq_wait_queue: list = []
        self._qq_ticket_seq: int = 0
        # 被更新消息取代（未及处理）的同人消息内容缓冲：
        # sender_key → [(author_name, content), ...]，并入下一次同人处理
        self._qq_superseded_msgs: dict = {}
        self._qq_state_lock = threading.Lock()

    # ── 会话互斥与 QQ 任务中断 ──

    @property
    def session_busy(self) -> bool:
        """是否有 AI 任务（CLI 或 QQ）正在占用会话"""
        return self._session_lock.locked()

    def _request_interrupt_qq(self) -> bool:
        """CLI 主线程 Ctrl+C 时调用：请求中断正在运行的 QQ Bot 任务

        v5.4.0+ 修复：中断请求后等待任务实际停止再打印最终提示——
        QQ 任务线程收尾时会清理终端思考显示区域（ANSI 上移擦除），
        立即打印的提示会被那次擦除覆盖，用户看不到"停止"提示文字。

        Returns:
            True=已发出中断请求 / False=没有正在运行的 QQ 任务
        """
        target = self._qq_active_thread
        if target is None or not target.is_alive():
            return False
        self._qq_interrupt_reason = "cli"
        self._qq_interrupt.set()
        print(f"\n{C_DIM}⏳ 已请求中断 QQ Bot 任务，等待其停止...{C_RESET}")
        # 等待任务收尾（终端清理完成后再打印，提示才不会被擦除）
        deadline = time.time() + 8.0
        stopped = False
        try:
            while time.time() < deadline:
                cur = self._qq_active_thread
                if cur is None or cur is not target or not target.is_alive():
                    stopped = True
                    break
                time.sleep(0.1)
        except KeyboardInterrupt:
            print()  # 等待期间再次 Ctrl+C：跳过等待，直接返回
            return True
        if stopped:
            print(f"{C_DIM}⏹️ QQ Bot 任务已停止{C_RESET}")
        else:
            print(f"{C_DIM}⏹️ 中断请求已发出，任务正在收尾...{C_RESET}")
        return True

    def _acquire_session_cli(self):
        """CLI 主线程获取会话锁（阻塞等待 QQ 任务完成）

        等待期间 Ctrl+C → 请求中断 QQ 任务后继续等待；
        无 QQ 任务却被占用（异常状态）→ 第二次 Ctrl+C 放弃本次输入。
        """
        while True:
            try:
                self._session_lock.acquire()
                break
            except KeyboardInterrupt:
                if self._request_interrupt_qq():
                    continue  # 已请求中断 QQ，继续等待锁释放
                raise        # 无 QQ 任务可中断 → 按常规中断处理

    def _qq_register_wait(self, sender_key: tuple) -> int:
        """QQ 消息进入等锁 FIFO 队列，返回到达票号（先到先得）"""
        with self._qq_state_lock:
            self._qq_ticket_seq += 1
            ticket = self._qq_ticket_seq
            self._qq_wait_queue.append((ticket, sender_key))
        return ticket

    def _qq_unregister_wait(self, ticket: int):
        """QQ 消息离开等锁队列（幂等）"""
        with self._qq_state_lock:
            self._qq_wait_queue = [
                (t, k) for (t, k) in self._qq_wait_queue if t != ticket]

    def _qq_has_newer_same_sender(self, sender_key: tuple, ticket: int) -> bool:
        """是否有更晚到达的同人消息仍在排队（本条已被新消息取代）"""
        with self._qq_state_lock:
            return any(t > ticket and k == sender_key
                       for (t, k) in self._qq_wait_queue)

    def _qq_add_superseded(self, sender_key: tuple, author_name: str,
                           content: str):
        """记录被新消息取代（未及处理）的同人消息内容，供下一条同人消息合并"""
        text = (content or "").strip()
        if not text:
            return
        with self._qq_state_lock:
            self._qq_superseded_msgs.setdefault(sender_key, []).append(
                (author_name or "", text))

    def _qq_pop_superseded(self, sender_key: tuple) -> list:
        """取出并清空同人消息缓冲（并入本次处理）"""
        with self._qq_state_lock:
            return self._qq_superseded_msgs.pop(sender_key, [])

    def _acquire_session_qq(self, sender_key: Optional[tuple] = None,
                            ticket: int = 0, timeout: float = 150.0) -> bool:
        """QQ 回调线程获取会话执行权（限时等待 + 同人中断替换 + FIFO）

        调度规则（v5.4.0+）：
        - 同一发送者（author_id+消息类型）的消息重复到达：请求中断其
          正在执行的任务（reason=superseded），让新消息尽快接管——
          被中断任务静默结束，新消息基于完整会话上下文继续处理；
        - 不同发送者 / CLI 任务：按到达顺序（FIFO）排队等待；
        - 群聊被动回复窗口仅 5 分钟，超时放弃并向 QQ 用户回复忙提示。

        Returns:
            True=已获得执行权（会话锁已持有）/ False=等待超时
        """
        deadline = time.time() + timeout
        while True:
            # 同人任务正在运行 → 发中断请求（被中断任务静默结束）
            if sender_key is not None and self._qq_task_owner == sender_key:
                self._qq_interrupt_reason = "superseded"
                self._qq_interrupt.set()
            remain = deadline - time.time()
            if remain <= 0:
                return False
            # FIFO：只有队首才尝试抢锁（防止后到消息抢占导致乱序，
            # 并为"过时检测"提供稳定的等待队列快照）
            with self._qq_state_lock:
                head = self._qq_wait_queue[0][0] if self._qq_wait_queue else None
            if head == ticket:
                if self._session_lock.acquire(timeout=min(remain, 0.2)):
                    return True
            else:
                time.sleep(0.05)
    
    def _init_config(self):
        """初始化配置"""
        self.global_config = GlobalConfig()
        
        workspace_base = Path(self.global_config.get_settings().get(
            "workspace_base",
            str(Path.home() / ".cbhcli" / "agents")
        ))
        self.agent_manager = AgentManager(workspace_base)
        self.token_counter = get_token_counter()
        self.subagent_scheduler = SubAgentScheduler()
    
    def _init_tools(self):
        """初始化工具系统"""
        self.tool_registry = ToolRegistry()
        self.tool_registry.register(TerminalTool())
        self.tool_registry.register(ReadTool())
        self.tool_registry.register(WriteTool())
        self.tool_registry.register(EditTool())
        self.tool_registry.register(PythonTool("default"))
        self.tool_registry.register(SkillsCreateTool(self))
        self.tool_registry.register(DelegateTaskTool(self))
        self.tool_registry.register(GrepTool())
        self.tool_registry.register(GlobTool())
        self.tool_registry.register(AskUserQuestionTool())
        self.tool_registry.register(ImageTool(self))
        self.tool_registry.register(ProcessTool())
        self.tool_registry.register(KillProcessTool())
        self.todo_tool = TodoTool()
        self.tool_registry.register(self.todo_tool)

        # cbhpacks 数据科学工具（默认关闭，用户可通过 /tools on 开启）
        self.tool_registry.register(BinsModelTool())
        self.tool_registry.register(BinaryModelTool())
        self.tool_registry.register(UnsModelTool())
        self.tool_registry.register(LinearModelTool())
        self.tool_registry.register(ColsSelectTool())
        self.tool_registry.register(ColsSelectJsTool())
        self.tool_registry.register(ColsEncodeTool())
        self.tool_registry.register(ColsOperateTool())
        self.tool_registry.register(DescDfTool())
        self.tool_registry.register(DescColTool())
        self.tool_registry.register(ConSqlTool())
        self.tool_registry.register(ConLinuxTool())
        self.tool_registry.register(GetRandomDataTool())
        # cbhpacks 建模护栏校验工具（默认关闭，/tools on 开启）
        self.tool_registry.register(CbhpacksHarnessTool())

        # QQ Bot 服务和工具
        self.qqbot_service = QQBotService()
        self.qqbot_send_tool = QQBotSendTool()
        self.qqbot_send_tool.set_service(self.qqbot_service)
        self.tool_registry.register(self.qqbot_send_tool)
        
        # 工具执行器（延迟初始化vector_store后添加memory_search）
        self.tool_executor = ToolExecutor(self.tool_registry)

        # 权限规则引擎（Harness 治理层，全局单例，Shift+Tab 热切换模式）
        self.permission_engine = PermissionEngine()
        self.tool_executor.permission_engine = self.permission_engine
    
    def _init_vector_store(self):
        """初始化向量存储（可选）"""
        self.vector_store: Optional[VectorStore] = None
        self.memory_indexer: Optional[MemoryIndexer] = None
        self.embedding_client = None
        self.rerank_client = None
        
        # 初始化嵌入模型客户端
        embedding_config = self.global_config.get_embedding_model()
        if embedding_config:
            try:
                self.embedding_client = EmbeddingClient(embedding_config)
            except Exception as e:
                print(f"⚠️  嵌入模型初始化失败: {e}")
        
        # 初始化重排序客户端
        rerank_config = self.global_config.get_rerank_model()
        if rerank_config:
            try:
                self.rerank_client = RerankClient(rerank_config)
            except Exception as e:
                print(f"⚠️  重排序模型初始化失败: {e}")
        
        # 只有在配置了嵌入模型时才初始化向量存储
        if self.embedding_client:
            try:
                vector_dir = Path.home() / ".cbhcli" / "vectors"
                self.vector_store = VectorStore(
                    vector_dir, 
                    embedding_client=self.embedding_client
                )
                self.memory_indexer = MemoryIndexer(self.vector_store)
                
                # 添加 memory_search 工具
                memory_search = MemorySearchTool(
                    vector_store=self.vector_store,
                    agent_manager=self.agent_manager,
                    app=self  # 传入 app 引用，用于自动获取当前 Agent 名称
                )
                self.tool_registry.register(memory_search)
                
                # 添加 knowledge_base 工具
                kb_tool = KnowledgeBaseTool(
                    vector_store=self.vector_store,
                    agent_manager=self.agent_manager,
                    rerank_client=self.rerank_client,
                    app=self  # 传入 app 引用
                )
                self.tool_registry.register(kb_tool)
            except Exception as e:
                print(f"⚠️  向量存储初始化失败: {e}")
        else:
            print("💡 提示: 使用 /model embedding add 配置嵌入模型以启用向量搜索功能")
    
    def _init_commands(self):
        """初始化命令系统"""
        self.command_parser = SlashCommandParser()
        
        register_agent_commands(self.command_parser, self)
        register_session_commands(self.command_parser, self)
        register_model_commands(self.command_parser, self)
        register_kb_commands(self.command_parser, self)
        register_embedding_commands(self.command_parser, self)
        register_mcp_commands(self.command_parser, self)
        register_skills_commands(self.command_parser, self)
        register_tools_commands(self.command_parser, self)
        register_qqbot_commands(self.command_parser, self)
        register_fallback_commands(self.command_parser, self)
        register_harness_commands(self.command_parser, self)
        register_chain_commands(self.command_parser, self)
        register_auth_commands(self.command_parser, self)   # /login /logout /whoami /ping
        
        # 注册help命令
        def help_handler(args):
            if args.strip():
                cmd = self.command_parser.get_command(args.strip())
                if cmd:
                    return f"/{cmd.name}\n{cmd.description}\n用法: /{cmd.name} {cmd.usage}"
                else:
                    return f"未知命令: {args}"
            else:
                return self.command_parser.get_help_text()
        
        self.command_parser.register(SlashCommand(
            name="help",
            description="显示帮助信息",
            usage="[command]",
            handler=help_handler
        ))
    
    def _init_ui(self):
        """初始化UI组件"""
        self.tool_verbose = False
        
        # 斜杠命令补全助手
        self._cmd_helper = SlashCommandHelper(self.command_parser)
        
        # 聊天输入框组件（基于 prompt_toolkit 原生补全系统）
        self._chat_input = ChatInputBox(self._cmd_helper, self)
    
    def _init_agent(self):
        """初始化Agent"""
        # 确保内置 Agent 存在（main/cbhpacks，幂等，不触发索引；v5.3.1）
        # 创建失败不阻止启动（磁盘异常等场景 main 缺失时下方 _load_agent 会自然降级）
        created = []
        try:
            created = self.agent_manager.ensure_builtin_agents()
        except Exception:
            pass
        # main 首次创建时才设置默认激活（默认 Agent 始终为 main）
        if "main" in created:
            self.global_config.set_active_agent("main")
        
        # 加载当前Agent
        self.current_agent_name: Optional[str] = None
        self.current_agent_config: Optional[AgentConfig] = None
        self.current_persona: Optional[AgentPersona] = None
        
        self.session: Optional[Session] = None
        self.context_window: Optional[ContextWindow] = None
        # 每轮对话自动保存开关（exec --no-save 时关闭，v5.2.6）
        self.autosave_history: bool = True
        self.llm_client: Optional[LLMClient] = None
        self.context_compressor: Optional[ContextCompressor] = None
        self.session_history: Optional[SessionHistoryManager] = None
        self.mcp_manager: Optional[MCPManager] = None
        self.skill_manager: Optional[SkillManager] = None
        self._agent_indexed: bool = False  # 标记是否已索引
        
        # Agent 链条状态
        self._active_chain = None          # 当前激活的 AgentChain
        self._chain_active_path: list = None  # 当前执行路径 ["main", "cbhcli", ...]
        self._chain_manager = None         # ChainManager 延迟初始化
        
        # 尝试加载上次活动的Agent
        active_agent = self.global_config.get_active_agent()
        if active_agent and self._load_agent(active_agent):
            pass
        else:
            self._load_agent("main")
    
    def _load_agent(self, agent_name: str, do_index: bool = False) -> bool:
        """加载指定Agent
        
        Args:
            agent_name: Agent名称
            do_index: 是否索引工作空间（默认不索引，由 /embedding 命令手动触发）
            
        Returns:
            是否加载成功
        """
        # 切换 Agent 时：先把当前会话保存到【旧】Agent 的 history（v5.2.6 修复：
        # 旧逻辑在下方先重建 session_history 指向新 Agent 工作空间，再由
        # _reset_session 保存旧会话，导致旧会话被误存到新 Agent 的 history
        # 目录，回头在旧 Agent 的 /history 里找不到这段对话）
        # 必须在旧组件（session_history 尚指向旧 Agent）被替换之前执行。
        prev_agent = self.current_agent_name
        if prev_agent and prev_agent != agent_name:
            self._autosave_session()

        config = self.agent_manager.load_agent(agent_name)
        if not config:
            return False
        
        self.current_agent_config = config
        self.current_agent_name = agent_name
        self.current_persona = self.agent_manager.load_agent_persona(agent_name)
        
        # 初始化LLM客户端
        model_name = config.primary_model or self.global_config.get_last_selected_model()
        if model_name:
            model_config = self.global_config.get_model(model_name)
            if model_config:
                self.llm_client = LLMClient(model_config)
                self.token_counter = get_token_counter(model_config.get("model"))
                self.context_compressor = ContextCompressor(
                    self.llm_client, self.token_counter,
                    workspace_path=config.workspace_path
                )
        
        # 初始化会话历史管理器
        self.session_history = SessionHistoryManager(config.workspace_path)
        
        # 初始化 MCP 管理器（每个 Agent 独立）
        self.mcp_manager = MCPManager(agent_name, config.workspace_path, self.tool_registry)
        
        # 初始化技能管理器（每个 Agent 独立）
        self.skill_manager = SkillManager(config.workspace_path)

        # Harness 组件（每个 Agent 独立，挂到工具执行器）
        self.hook_manager = HookManager(config.workspace_path, agent_name)
        self.checkpoint_manager = CheckpointManager(config.workspace_path)
        self.tool_executor.hook_manager = self.hook_manager
        self.tool_executor.checkpoint_manager = self.checkpoint_manager

        # 应用 Agent 工具开关设置
        self.tool_registry.set_disabled_tools(config.disabled_tools or [])
        
        # 索引 Agent 工作空间（如果向量数据库可用，且尚未索引）
        if do_index and not self._agent_indexed and self.memory_indexer and config.workspace_path.exists():
            try:
                segments = self.memory_indexer.index_agent_workspace(
                    agent_name, config.workspace_path
                )
                if segments > 0:
                    print(f"📚 已索引 {segments} 个段落到向量数据库")
                self._agent_indexed = True  # 标记已索引，防止重复
            except Exception as e:
                print(f"⚠️  索引工作空间失败: {e}")
        
        # 会话已在函数开头保存到旧 Agent 的 history，此处跳过再保存
        self._reset_session(save_current=False)

        # Agent 链条：恢复持久化的激活状态
        if not getattr(self, '_active_chain', None):
            saved_chain_name = self.global_config.get_active_chain(agent_name)
            if saved_chain_name:
                from cbhcli_pkg.commands.chain_cmd import _get_chain_manager
                cm = _get_chain_manager(self)
                saved_chain = cm.get_chain(saved_chain_name)
                if saved_chain:
                    # 校验 Agent 存在性
                    missing = saved_chain.validate(self.agent_manager)
                    if not missing and saved_chain.get_root_agent() == agent_name:
                        from cbhcli_pkg.commands.chain_cmd import _activate_chain
                        _activate_chain(self, saved_chain)
                        print(f"{C_DIM}🔗 已恢复链条: {saved_chain_name}{C_RESET}")
        else:
            # 已有激活链条：检查是否匹配当前 Agent
            chain = self._active_chain
            root = chain.get_root_agent()
            if agent_name != root:
                # 切换的 Agent 不是当前链条的元 Agent，取消链条绑定
                from cbhcli_pkg.commands.chain_cmd import _deactivate_chain
                _deactivate_chain(self)
                print(f"{C_DIM}💡 切换 Agent 导致链条绑定已取消{C_RESET}")
            else:
                # 重新注入链条信息
                from cbhcli_pkg.commands.chain_cmd import _inject_chain_prompt, _register_call_agent_tool
                _inject_chain_prompt(self, chain)
                _register_call_agent_tool(self, chain)

        # SessionStart 钩子（stdout 打印给用户）
        if self.hook_manager and self.hook_manager.has_hooks("SessionStart"):
            decision = self.hook_manager.run_simple(
                "SessionStart",
                session_id=self.session.id if self.session else "")
            for line in decision.outputs:
                print(f"{C_DIM}[hook:SessionStart] {line}{C_RESET}")
            for warn in decision.warnings:
                print(f"{C_DIM}⚠️ 钩子: {warn}{C_RESET}")
        return True

    def switch_model(self, model_config: dict):
        """原地切换模型，保留当前会话全部内容

        供 /model use 调用：仅替换 LLM 客户端及关联组件（token计数/压缩器/
        上下文窗口限制），会话消息原样保留，系统提示原地更新
        （模型名称、视觉能力描述可能随模型变化）。

        Args:
            model_config: 新模型配置字典
        """
        self.llm_client = LLMClient(model_config)
        self.token_counter = get_token_counter(model_config.get("model"))
        self.context_compressor = ContextCompressor(
            self.llm_client, self.token_counter,
            workspace_path=getattr(self.current_agent_config, "workspace_path", None)
        )

        # 更新上下文窗口的模型限制（新模型的 context_limit 可能不同）
        if self.context_window:
            self.context_window.model_limit = self.llm_client.context_limit

        # 原地更新系统提示（会话消息不受影响）
        self._update_system_prompt()
    
    def _reset_session(self, save_current: bool = True):
        """重置会话
        
        Args:
            save_current: 是否保存当前会话（默认保存）
        """
        if not self.current_agent_config:
            return
        
        # 保存当前会话到 history 文件夹
        if save_current and self.session and len(self.session.messages) > 1:
            try:
                ctx_msgs = self.session.get_context_messages()
                # v5.3.1+（问题7）：记录会话工作空间（当前目录），
                # Web 侧边栏按工作空间分类展示
                self.session_history.save_session(
                    ctx_msgs, self.session.id, workspace=os.getcwd(),
                    display_messages=self.session.get_display_messages())
            except Exception:
                pass
        
        # 重置 Python 会话（清空变量记忆）
        remove_python_session("default")

        self.session = Session(agent_name=self.current_agent_name)

        # 可观测性 tracer（每会话一个 JSONL 文件，挂到工具执行器）
        self.tracer = Tracer(self.current_agent_config.workspace_path,
                             self.session.id)
        self.tool_executor.tracer = self.tracer
        self.tool_executor.session_id = self.session.id

        # 权限模式回落默认 + 确认状态随新会话重置
        if self.permission_engine:
            self.permission_engine.reset_to_default()
        self.tool_executor.no_more_confirmations = False

        # 获取模型名称
        model_name = ""
        if self.llm_client and hasattr(self.llm_client, 'model_name'):
            model_name = self.llm_client.model_name
        elif self.current_agent_config.primary_model:
            model_name = self.current_agent_config.primary_model

        # 读取 memory.md 内容，始终包含在系统提示中
        memory_content = self._load_memory_md()

        # 获取已激活技能的提示内容
        active_skills_prompt = ""
        if self.skill_manager:
            active_skills_prompt = self.skill_manager.build_skills_prompt()

        supports_vision = self.llm_client.supports_vision if self.llm_client else False
        system_prompt = self.current_persona.build_system_prompt(
            agent_name=self.current_agent_name or "",
            model_name=model_name,
            memory_content=memory_content,
            active_skills_prompt=active_skills_prompt,
            cwd=os.getcwd(),
            supports_vision=supports_vision
        )
        # 注入当前权限模式说明（readonly/auto/yolo 时告知模型行为边界）
        system_prompt += self._permission_mode_note()
        system_token_count = self.token_counter.count_tokens(system_prompt)
        self.session.add_message("system", system_prompt, token_count=system_token_count)
        
        # 计算 OpenAI tools schema 的 token 开销
        openai_tools = self.tool_registry.get_openai_tools()
        tools_schema_tokens = 0
        if openai_tools:
            tools_schema_tokens = self.token_counter.count_tokens(
                json.dumps(openai_tools, ensure_ascii=False)
            )
        
        # 初始化上下文窗口
        model_limit = DEFAULT_CONTEXT_LIMIT
        if self.llm_client:
            model_limit = self.llm_client.context_limit
        
        self.context_window = ContextWindow(
            model_limit=model_limit,
            compression_ratio=self.current_agent_config.context_limit_ratio or DEFAULT_COMPRESSION_RATIO,
            tools_schema_tokens=tools_schema_tokens
        )

        # 全屏模式：新会话 → 另起一份 transcript（S-11）
        try:
            if getattr(self, "_fs_ui", None) is not None:
                self._fs_ui.start_transcript(
                    self._transcript_path()
                    if getattr(self, "autosave_history", True) else None)
        except Exception:
            pass

    def _update_system_prompt(self):
        """原地更新当前会话的系统提示词（不重置会话，保留对话历史）
        
        用于 MCP 工具或技能变化后，刷新系统提示中的工具描述和技能内容。
        """
        if not self.session or not self.current_persona or not self.current_agent_config:
            return
        
        # 获取模型名称
        model_name = ""
        if self.llm_client and hasattr(self.llm_client, 'model_name'):
            model_name = self.llm_client.model_name
        elif self.current_agent_config.primary_model:
            model_name = self.current_agent_config.primary_model
        
        memory_content = self._load_memory_md()
        
        active_skills_prompt = ""
        if self.skill_manager:
            active_skills_prompt = self.skill_manager.build_skills_prompt()
        
        supports_vision = self.llm_client.supports_vision if self.llm_client else False
        system_prompt = self.current_persona.build_system_prompt(
            agent_name=self.current_agent_name or "",
            model_name=model_name,
            memory_content=memory_content,
            active_skills_prompt=active_skills_prompt,
            cwd=os.getcwd(),
            supports_vision=supports_vision
        )
        # 注入当前权限模式说明（与 _reset_session 保持一致）
        system_prompt += self._permission_mode_note()

        # 原地替换 system 消息
        if self.session.messages and self.session.messages[0].role == "system":
            self.session.messages[0].content = system_prompt
            self.session.messages[0].token_count = self.token_counter.count_tokens(system_prompt)
        else:
            # 没有 system 消息则插入
            msg = Message(
                role="system",
                content=system_prompt,
                token_count=self.token_counter.count_tokens(system_prompt)
            )
            self.session.messages.insert(0, msg)
        
        # 更新 tools schema tokens（MCP/skills 变化可能改变工具列表）
        if self.context_window:
            openai_tools = self.tool_registry.get_openai_tools()
            if openai_tools:
                self.context_window.tools_schema_tokens = self.token_counter.count_tokens(
                    json.dumps(openai_tools, ensure_ascii=False)
                )
            else:
                self.context_window.tools_schema_tokens = 0
    
    # ==================================================================
    #  权限模式管理（Harness 治理层）
    # ==================================================================

    def cycle_permission_mode(self) -> str:
        """Shift+Tab 循环切换权限模式（由输入框快捷键调用）

        Returns:
            切换后的新模式名
        """
        old_mode = self.permission_engine.mode
        new_mode = self.permission_engine.cycle_mode()
        if getattr(self, "tracer", None):
            self.tracer.log_mode_change(old_mode, new_mode)
        # 模式说明注入系统提示（原地更新，不影响会话）
        self._update_system_prompt()
        return new_mode

    def set_permission_mode(self, mode: str) -> bool:
        """/mode 命令设置权限模式"""
        if not self.permission_engine or mode not in MODE_META:
            return False
        old_mode = self.permission_engine.mode
        self.permission_engine.set_mode(mode)
        if getattr(self, "tracer", None):
            # 模式变更审计：tracer 镜像统一上报（v5.4.0，见 core/tracer.py）
            self.tracer.log_mode_change(old_mode, mode)
        self._update_system_prompt()
        return True

    def _permission_mode_note(self) -> str:
        """根据当前权限模式生成注入系统提示的说明文本"""
        if not getattr(self, "permission_engine", None):
            return ""
        from cbhcli_pkg.core.permissions import build_mode_note
        return build_mode_note(self.permission_engine.mode)

    def _load_memory_md(self) -> str:
        """读取 memory.md 文件内容
        
        Returns:
            memory.md 的内容，如果文件不存在返回空字符串
        """
        if not self.current_agent_config:
            return ""
        
        memory_file = self.current_agent_config.workspace_path / "memory.md"
        if memory_file.exists():
            try:
                content = memory_file.read_text(encoding='utf-8')
                # 移除模板说明部分，只保留实际内容
                lines = content.split('\n')
                # 跳过 "---" 之前的行
                in_content = False
                content_lines = []
                for line in lines:
                    if line.strip() == '---':
                        in_content = True
                        continue
                    if in_content:
                        content_lines.append(line)
                return '\n'.join(content_lines).strip()
            except Exception:
                pass
        return ""
    
    # ════════════════════════════════════════════════
    # QQ Bot 消息处理回调
    # ════════════════════════════════════════════════
    
    def _create_qqbot_callback(self, bot_name: str):
        """创建 QQ Bot 消息处理回调
        
        将 QQ 消息转发给指定 Agent 进行 AI 处理，然后将回复发回 QQ。
        
        QQ 与 CLI 共享同一个会话 (app.session)，这样：
        - CLI 和 QQ 的对话上下文互通
        - /reset /new 在 QQ 端触发时，与 CLI 端行为一致（保存历史 + 新建会话）
        - 历史会话自动保存到 agent 的 history/ 文件夹
        
        Args:
            bot_name: QQ Bot 名称
            
        Returns:
            回调函数 (QQMessage) -> str
        """
        app_ref = self  # 捕获引用
        
        def handle_qq_message(qq_msg) -> str:
            """处理 QQ 消息：转发给 Agent → AI 处理 → 返回回复

            v5.3.1（QQ并发修复）：与 CLI 共享同一会话，AI 请求全程持有
            会话锁串行执行；CLI 端 Ctrl+C 可通过 interrupt_event 中断本任务。

            v5.4.0+（消息调度）：
            - 消息处理运行在独立线程（message_handler 已异步化），任务
              执行期间新消息可实时进入本函数参与调度（不再积压丢失）；
            - 同一发送者再次发消息 → 中断其正在执行的任务，新消息接管
              （被中断任务静默结束，新消息基于完整上下文继续处理）；
            - 不同发送者 → FIFO 排队等待前一个任务结束再执行；
            - 排队期间被更新消息取代的本条 → 内容并入下一条合并处理。
            """
            sender_key = (qq_msg.author_id or "", qq_msg.message_type or "")
            # ---- 调度：FIFO 注册 + 等待执行权（同人中断 / 异人排队）----
            ticket = app_ref._qq_register_wait(sender_key)
            try:
                if not app_ref._acquire_session_qq(sender_key=sender_key,
                                                   ticket=ticket,
                                                   timeout=150.0):
                    return ("⏳ 当前有其他任务正在处理，暂时无法响应。"
                            "请稍后再发消息。")
                # 已获执行权。若排队期间又有更新的同人消息到达，本条已被
                # 取代：内容记入缓冲并入下一条处理，本次静默放弃（不回复）
                if app_ref._qq_has_newer_same_sender(sender_key, ticket):
                    app_ref._qq_add_superseded(sender_key, qq_msg.author_name,
                                               qq_msg.content)
                    app_ref._session_lock.release()
                    return ""
                # 取出先前被取代的同人消息（连发场景），本次一并注入处理
                pending_msgs = app_ref._qq_pop_superseded(sender_key)
                # 登记本任务（供 CLI Ctrl+C / 后续同人消息判断归属）
                app_ref._qq_active_thread = threading.current_thread()
                app_ref._qq_task_owner = sender_key
                app_ref._qq_interrupt_reason = None
                app_ref._qq_interrupt.clear()
                try:
                    return _handle_qq_message_locked(app_ref, bot_name, qq_msg,
                                                     pending_msgs=pending_msgs)
                finally:
                    # 先清登记（防止同人新消息误判归属），再释放锁
                    app_ref._qq_active_thread = None
                    app_ref._qq_task_owner = None
                    app_ref._session_lock.release()
            finally:
                app_ref._qq_unregister_wait(ticket)

        def _handle_qq_message_locked(app_ref, bot_name: str, qq_msg,
                                      pending_msgs: list = None) -> str:
            """QQ 消息实际处理逻辑（调用方必须已持有会话锁）

            Args:
                pending_msgs: 被更新的同人消息取代（未及处理）的消息内容
                    列表 [(author_name, content), ...]，本次一并注入处理
            """
            from cbhcli_pkg.core.model import LLMClient
            
            # ---- 斜杠命令处理 ----
            content = qq_msg.content.strip()
            session_key = (qq_msg.author_id, qq_msg.message_type)            
            if content.startswith('/'):
                cmd = content.split()[0].lower()
                
                if cmd in ('/reset', '/new'):
                    # 与 CLI 的 /reset /new 行为一致：保存当前会话到 history，然后新建会话
                    if app_ref.session and app_ref.session_history and len(app_ref.session.messages) > 1:
                        try:
                            ctx_msgs = app_ref.session.get_context_messages()
                            app_ref.session_history.save_session(ctx_msgs, app_ref.session.id)
                        except Exception:
                            pass
                    # 重置会话（会自动保存历史 + 创建新会话 + 重建系统提示）
                    app_ref._reset_session(save_current=True)
                    # 清空 message_handler 上下文
                    bot = app_ref.qqbot_service._instances.get(bot_name)
                    if bot and bot.message_handler:
                        bot.message_handler._contexts.pop(session_key, None)
                    return "✅ 会话已重置，新对话已开启。（历史会话已保存）"
                
                elif cmd == '/ctx':
                    if not app_ref.session:
                        return "📊 当前无活跃会话。"
                    import json as _json
                    total = 0
                    for m in app_ref.session.messages:
                        total += app_ref.token_counter.count_tokens(
                            _json.dumps(m.to_dict(), ensure_ascii=False)
                        )
                    model_limit = app_ref.llm_client.context_limit if app_ref.llm_client else 128000
                    pct = total / model_limit * 100 if model_limit else 0
                    return f"📊 上下文: {total:,} tokens / {model_limit:,} ({pct:.1f}%)，共 {len(app_ref.session.messages)} 条消息。"
                
                elif cmd == '/comp':
                    if not app_ref.session:
                        return "📊 当前无活跃会话，无需压缩。"
                    sess = app_ref.session
                    # 简单压缩：保留 system + 最近6条
                    system_msgs = [m for m in sess.messages if m.role == "system"]
                    other_msgs = [m for m in sess.messages if m.role != "system"]
                    kept = other_msgs[-6:] if len(other_msgs) > 6 else other_msgs
                    sess.messages = system_msgs + kept
                    import json as _json
                    total = sum(
                        app_ref.token_counter.count_tokens(_json.dumps(m.to_dict(), ensure_ascii=False))
                        for m in sess.messages
                    )
                    return f"✅ 上下文已压缩，当前 {total} tokens，{len(sess.messages)} 条消息。"
            
            # ---- AI 处理 ----
            # 1. 确定目标 Agent
            bot_config = app_ref.qqbot_service.config_manager.get(bot_name)
            target_agent = bot_config.target_agent if bot_config and bot_config.target_agent else app_ref.current_agent_name
            if not target_agent:
                return "⚠️ 没有可用的 Agent，请先 /agent use <名称>"
            
            # 2. 检查模型和会话
            if not app_ref.llm_client:
                return "⚠️ 模型未配置"
            if not app_ref.session:
                return "⚠️ 会话未初始化"
            
            # 3. 直接使用 app_ref 的会话和模型（与 CLI 共享同一会话）
            llm = app_ref.llm_client
            session = app_ref.session
            
            # 4. 构建上下文消息
            context_prefix = (
                f"[QQ消息 - 请直接文字回复，不要使用工具询问用户]\n"
                f"来自用户: {qq_msg.author_name}\n"
                f"消息类型: {'群聊' if qq_msg.message_type == 'group' else '私聊'}\n"
            )
            if qq_msg.group_id:
                context_prefix += f"群ID: {qq_msg.group_id}\n"
            
            # 处理附件（含引用消息附件）
            image_base64_list = []
            download_dir = Path.home() / ".cbhcli" / "qqbot_downloads"

            def _download_attachment(att) -> str:
                """下载单个附件到本地，返回本地路径（失败返回空串）

                v5.3.1 修复：QQ 官方附件 url 常不带协议头（如
                //multimedia.nt.qq.com/...），直接 requests.get 会抛
                MissingSchema 异常导致附件"识别不到"——补 https: 前缀。
                """
                url = att.get('url', '') or ''
                fn = att.get('filename', '') or 'unnamed'
                if not url:
                    return ""
                if url.startswith('//'):
                    url = 'https:' + url
                elif not url.startswith(('http://', 'https://')):
                    url = 'https://' + url.lstrip('/')
                try:
                    import requests as _r
                    file_resp = _r.get(url, timeout=30)
                    if file_resp.status_code == 200:
                        safe_fn = fn.replace('/', '_').replace('\\', '_')
                        local_path = str(download_dir / safe_fn)
                        counter = 1
                        while Path(local_path).exists():
                            name, ext = safe_fn.rsplit('.', 1) if '.' in safe_fn else (safe_fn, '')
                            local_path = str(download_dir / f"{name}_{counter}.{ext}" if ext else f"{name}_{counter}")
                            counter += 1
                        with open(local_path, 'wb') as f:
                            f.write(file_resp.content)
                        return local_path
                except Exception:
                    pass
                return ""

            def _describe_attachments(att_list, ref_prefix: str = "") -> list:
                """生成附件描述列表，图片在视觉模型可用时直接编入 image_base64_list"""
                parts = []
                for att in (att_list or []):
                    ct = att.get('content_type', '')
                    fn = att.get('filename', '') or 'unnamed'
                    local_path = _download_attachment(att)

                    if ct.startswith('image/'):
                        parts.append(f"[{ref_prefix}图片: {fn}]")
                        if local_path:
                            parts[-1] += f" → {local_path}"
                            if llm.supports_vision:
                                try:
                                    import base64 as _b64
                                    with open(local_path, 'rb') as f:
                                        image_base64_list.append(_b64.b64encode(f.read()).decode('utf-8'))
                                except Exception:
                                    pass
                    elif ct.startswith('video/'):
                        parts.append(f"[{ref_prefix}视频: {fn}]")
                        if local_path:
                            parts[-1] += f" → {local_path}"
                    elif ct.startswith('audio/') or ct == 'voice':
                        # 语音消息：优先用 QQ 官方 ASR，没有则自动调用本地脚本识别
                        # （引用消息中的语音不覆盖正文，仅作为引用内容展示）
                        asr_text = att.get('asr_refer_text', '')
                        if asr_text:
                            if not ref_prefix:
                                qq_msg.content = asr_text
                            parts.append(f"[{ref_prefix}语音识别: {asr_text}]")
                        elif local_path and not ref_prefix:
                            try:
                                import subprocess as _sp
                                script = "/home/administrator/.cbhcli/agents/qqbot/skills/qq-voice-recognition/script/recognize_qq_voice.py"
                                result = _sp.run(
                                    ["python3", script, local_path],
                                    capture_output=True, text=True, timeout=60
                                )
                                if result.returncode == 0 and result.stdout.strip():
                                    asr_text = result.stdout.strip()
                                    qq_msg.content = asr_text
                                    parts.append(f"[{ref_prefix}语音识别: {asr_text}]")
                                else:
                                    parts.append(f"[{ref_prefix}语音: {fn}] → {local_path}")
                            except Exception:
                                parts.append(f"[{ref_prefix}语音: {fn}] → {local_path}")
                        else:
                            parts.append(f"[{ref_prefix}语音: {fn}]")
                    else:
                        parts.append(f"[{ref_prefix}文件: {fn}]")
                        if local_path:
                            parts[-1] += f" → {local_path}"
                return parts

            # ── 引用消息注入（v5.4.0+ 修复：无论有无附件都必须注入）──
            # QQ 引用回复时 content 只有新文本（或空），被引用内容在
            # ref_content/ref_attachments 中，必须显式带给 AI。
            # 旧实现把该逻辑放在"有附件"条件块内——引用纯文本消息
            # （双方均无附件）时引用内容被整段丢弃（表现为"识别不到引用"）。
            ref_desc_parts = []
            if qq_msg.ref_attachments:
                download_dir.mkdir(parents=True, exist_ok=True)
                ref_desc_parts.extend(
                    _describe_attachments(qq_msg.ref_attachments,
                                          ref_prefix="引用"))
            if qq_msg.ref_content:
                who = f" {qq_msg.ref_author_name}" if qq_msg.ref_author_name else ""
                ref_desc_parts.insert(0, f"引用{who}: {qq_msg.ref_content}")
            if ref_desc_parts:
                context_prefix += "用户引用了一条历史消息:\n"
                for p in ref_desc_parts:
                    context_prefix += f"  {p}\n"

            # ── 当前消息附件处理 ──
            if qq_msg.attachments:
                download_dir.mkdir(parents=True, exist_ok=True)
                att_desc_parts = _describe_attachments(qq_msg.attachments)
                if att_desc_parts:
                    context_prefix += f"附件已下载到 {download_dir}/:\n"
                    for p in att_desc_parts:
                        context_prefix += f"  {p}\n"
                    context_prefix += "你可以使用 read 工具读取文件内容。\n"

            # ── 被取代的同人消息合并注入（v5.4.0+ 连发场景）──
            if pending_msgs:
                context_prefix += "用户在此之前还连发过以下消息（一并处理）:\n"
                for _an, _ct in pending_msgs:
                    context_prefix += f"  [{_an}]: {_ct}\n"

            context_prefix += f"\n用户消息: {qq_msg.content}"

            # 5. 创建 AIHandler 并处理（使用 app_ref 的会话，与 CLI 共享）
            handler = AIHandler(
                llm_client=llm,
                session=session,
                tool_executor=app_ref.tool_executor,
                token_counter=app_ref.token_counter,
            )
            handler.subagent_scheduler = app_ref.subagent_scheduler
            handler.agent_name = target_agent
            # v5.3.1（QQ并发修复）：注入中断事件——CLI 端 Ctrl+C 置位后，
            # 流式循环/工具循环检测点抛 KeyboardInterrupt 立即中止本任务
            # （5.5.7 适配：AIHandler 中断机制已重构为 abort_event/_check_abort，
            #  此处直接复用 app 级共享的 _qq_interrupt 事件，与 CLI 端
            #  _request_interrupt_qq / 同人新消息接管中断共用同一事件源）
            handler.abort_event = app_ref._qq_interrupt
            # 注入备用主模型列表（与 CLI handler 保持一致）
            from cbhcli_pkg.config.global_config import GlobalConfig
            gc = GlobalConfig()
            handler.fallback_models = gc.get_fallback_models()

            # 注入上下文压缩相关组件（用于 ReAct 循环内自动压缩）
            handler.context_compressor = app_ref.context_compressor
            handler.context_window = app_ref.context_window
            handler.auto_compress = True

            old_confirm = app_ref.tool_executor.no_more_confirmations
            app_ref.tool_executor.no_more_confirmations = True

            # v5.4.0+（审计）：QQ 会话运行中状态即时同步到 cbhcli admin
            # （"运行中"实时列表 + 运行中会话详情），结束时收敛 idle。
            # 与 CLI 端 _handle_ai_request 的审计口径保持一致；流式思考/
            # 正文内容由 AIHandler 内置审计上报（_audit_stream）。
            _audit_sid = session.id if session else ""
            _audit_agent = target_agent or (app_ref.current_agent_name or "main")
            try:
                from cbhcli_pkg.core import web_notify as _wn
                _audit_title = (_wn.session_title_of(session)
                                or (qq_msg.content or "")[:50])
            except Exception:
                _audit_title = (qq_msg.content or "")[:50]
            try:
                from cbhcli_pkg.auth import get_reporter
                if _audit_sid:
                    get_reporter().report_status(
                        _audit_sid, agent=_audit_agent, title=_audit_title,
                        workspace=os.getcwd(), status="running",
                        surface="qqbot")
                    get_reporter().report_event(
                        "session_round_start", session_id=_audit_sid,
                        prompt=context_prefix[:2000], surface="qqbot")
            except Exception:
                pass

            try:
                # 清理孤儿 tool 消息（持久会话中上轮遗留，无前置 tool_calls 会导致 API 400）
                msgs = session.messages
                cleaned = []
                for i, m in enumerate(msgs):
                    if m.role == "tool":
                        has_tool_calls = False
                        for j in range(i - 1, -1, -1):
                            prev = msgs[j]
                            if prev.role == "assistant":
                                if prev.tool_calls:
                                    has_tool_calls = True
                                break
                            elif prev.role == "tool":
                                continue
                            else:
                                break
                        if not has_tool_calls:
                            continue
                    cleaned.append(m)
                session.messages = cleaned

                # v4.9.5+: process_request 不再接受 images 参数
                # 如有图片，先手动追加带图 user 消息到会话
                if image_base64_list:
                    # 将图片作为单独的 user 消息追加（多模态格式）
                    img_note = f"[QQ附件图片 {len(image_base64_list)} 张]"
                    img_msg = Message(
                        role="user",
                        content=img_note,
                        token_count=app_ref.token_counter.count_tokens(img_note),
                        images=image_base64_list
                    )
                    session.messages.append(img_msg)

                response = handler.process_request(context_prefix)
                reply = response or "（AI 未返回内容）"
                
                # 存储 AI 回复到 message_handler 上下文
                bot = app_ref.qqbot_service._instances.get(bot_name)
                if bot and bot.message_handler:
                    from cbhcli_pkg.qqbot.message_handler import QQMessage
                    ctx_key = (qq_msg.author_id, qq_msg.message_type)
                    reply_msg = QQMessage(
                        msg_id="ai_" + qq_msg.msg_id,
                        content=reply,
                        author_id=qq_msg.author_id,
                        author_name="AI",
                        timestamp="",
                        event_type="",
                        message_type=qq_msg.message_type,
                        role="assistant",
                    )
                    bot.message_handler._contexts[ctx_key].append(reply_msg)
                
                return reply
            except KeyboardInterrupt:
                # CLI 端 Ctrl+C / 同人新消息接管 中断了本任务（interrupt_
                # event 检测点抛出）——按中断原因决定是否回复：
                # superseded（同人新消息接管）静默结束，避免刷屏误导
                # （新消息的回复即将发出）
                _reason = getattr(app_ref, "_qq_interrupt_reason", None)
                if _reason == "superseded":
                    return ""
                return "⏹️ 任务已被 CLI 端中断（用户按了 Ctrl+C）。如需继续请重新发送消息。"
            except Exception as e:
                import logging
                logging.getLogger(__name__).error(f"QQ消息AI处理失败: {e}", exc_info=True)
                return f"抱歉，处理消息时出错了：{e}"
            finally:
                app_ref.tool_executor.no_more_confirmations = old_confirm
                # v5.4.0+（审计）：状态收敛 idle（正常/中断/异常出口统一）
                try:
                    from cbhcli_pkg.auth import get_reporter
                    if _audit_sid:
                        get_reporter().report_status(
                            _audit_sid, agent=_audit_agent, status="idle",
                            surface="qqbot")
                        get_reporter().report_event(
                            "session_round_complete", session_id=_audit_sid,
                            surface="qqbot")
                except Exception:
                    pass
                # 每轮 QQ 对话结束自动保存到 history（与 CLI 逻辑一致，v5.2.6）
                # _autosave_session 内部有 autosave_history 开关 + try/except 保护，
                # 同 session_id 幂等覆盖同一文件，正常/异常出口统一落盘
                app_ref._autosave_session()
        
        return handle_qq_message
    
    def _compress_context(self, instructions: str = "") -> bool:
        """压缩上下文

        Args:
            instructions: 可选的压缩指令（保留/丢弃重点），透传给摘要模型
        """
        if not self.context_compressor or not self.session:
            return False
        before = self.session.get_total_tokens(self.token_counter)
        target_tokens = self.context_window.compression_target()
        success = self.context_compressor.compress(
            self.session, target_tokens, instructions=instructions or None)
        if getattr(self, "tracer", None):
            after = self.session.get_total_tokens(self.token_counter)
            self.tracer.log_compress(success, before, after)
        return success
    
    def _check_and_compress_context(self):
        """检查并自动压缩上下文"""
        if not self.context_window or not self.session:
            return
        
        total_tokens = self.session.get_total_tokens(self.token_counter)
        self.context_window.update(total_tokens)
        
        if (self.current_agent_config and
            self.current_agent_config.auto_compress and
            self.context_window.needs_compression()):
            print(f"\n{C_DIM}上下文接近上限 ({self.context_window.get_status_text()})")
            print("正在自动压缩...")
            if self._compress_context():
                print("上下文已压缩")
            else:
                err = getattr(self.context_compressor, "last_error", None)
                if err:
                    print(f"压缩失败: {err}")
                else:
                    print("压缩失败")
    
    def run(self):
        """主运行循环（P1：按 CBHCLI_UI 安装输出 SINK，见契约 §12）

        - `CBHCLI_UI=sink`：安装**透传** SINK（输出字节不变，用于验证代理本身）
        - 其它值（含默认 `legacy`）：不安装，行为与改造前完全一致
        """
        from cbhcli_pkg.core.ui.sink import install, ui_mode, uninstall

        # v5.5.2：进入界面前实测终端 emoji 渲染宽度（xterm.js=1，多数终端=2），
        # 使 prompt_toolkit 差分重绘的光标跟踪与终端实际一致——否则行内失配
        # 会导致滚动条多重残影/双轨道/文字尾巴错乱（用户实测 JupyterLab 终端）。
        try:
            import sys as _sys
            if _sys.stdout.isatty() and _sys.stdin.isatty():
                from cbhcli_pkg.core.text_width import probe_emoji_width
                probe_emoji_width()
        except Exception:
            pass

        mode = ui_mode()
        if mode == "fullscreen":
            # H-07：非 TTY / TERM=dumb 自动回退内联模式
            if self._can_use_fullscreen():
                self._run_fullscreen()
            else:
                self._run_inner()
            return
        if mode != "sink":
            self._run_inner()
            return

        install()
        try:
            self._run_inner()
        finally:
            uninstall()

    def _run_inner(self):
        """主运行循环（原实现，P1 未改动）"""
        self._show_welcome()
        
        while True:
            try:
                user_input = self._get_input()
                
                if not user_input:
                    continue
                
                if user_input.lower() == 'quit':
                    # 退出前保存当前会话（统一走 _autosave_session：
                    # 同时获得审计快照上报，v5.4.0）
                    self._autosave_session()
                    # v5.4.0（认证系统）：会话结束事件 + 上报器同步 flush
                    try:
                        from cbhcli_pkg.auth import get_reporter
                        _rep_quit = get_reporter()
                        if self.session:
                            _rep_quit.report_status(self.session.id, status="idle")
                            _rep_quit.report_event(
                                "session_end", session_id=self.session.id,
                                reason="quit")
                        _rep_quit.stop()
                    except Exception:
                        pass
                    print("\n再见!")
                    break
                
                self._print_user_input(user_input)
                
                # 处理命令
                is_command, output = self.command_parser.execute(user_input)
                if is_command:
                    print(f"\n{output}\n")
                    continue
                # 命令识别但执行失败（如异常），或未知斜杠命令，也需要输出错误而非 fallthrough 到 AI
                if output:
                    print(f"\n{output}\n")
                    continue
                
                # 处理AI请求
                if self.llm_client and self.session:
                    # 认证拦截（v5.4.0）：未登录/凭据失效时不允许发起对话，
                    # 其他本地配置类命令（/model、/tools 等）不受影响
                    try:
                        from cbhcli_pkg.auth import require_login
                        if not require_login("cli", interactive=False):
                            self._print_login_hint()
                            continue
                    except Exception:
                        pass  # 认证系统故障绝不影响对话主流程
                    # v5.3.1：QQ 任务运行中时提示等待（命令仍可正常执行，
                    # 但 AI 请求必须串行——CLI 与 QQ 共享同一会话）
                    if self.session_busy:
                        print(f"\n{C_DIM}⏳ QQ Bot 任务正在处理中，等待其完成...（Ctrl+C 可中断它）{C_RESET}")
                    self._handle_ai_request(user_input)
                else:
                    print(f"\n{C_DIM}当前Agent未配置模型。请使用 /model 命令配置模型。{C_RESET}")
                
            except KeyboardInterrupt:
                # v5.3.1：QQ 任务运行中时，Ctrl+C 优先用于中断 QQ 任务
                if self._request_interrupt_qq():
                    continue
                print(f"\n\n{C_DIM}操作被中断。输入 'quit' 退出。{C_RESET}")
                continue
            except Exception as e:
                print(f"\n错误: {str(e)}{C_RESET}")
                continue

    # ------------------------------------------------------------------
    #  全屏模式（P4：真实 app 接线）
    # ------------------------------------------------------------------
    @staticmethod
    def _can_use_fullscreen() -> bool:
        """全屏模式前置条件（契约 H-07）：真实 TTY 且 TERM 不是 dumb"""
        try:
            if not sys.stdout.isatty() or not sys.stdin.isatty():
                return False
        except Exception:
            return False
        if (os.environ.get("TERM") or "").strip().lower() == "dumb":
            return False
        return True

    def _transcript_path(self) -> str:
        """transcript 文件路径（契约 S-11）"""
        agent = self.current_agent_name or "main"
        sid = (getattr(self.session, "id", "") or "nosession")[:8]
        base = Path.home() / ".cbhcli" / "agents" / agent / "history" / "transcripts"
        return str(base / f"{time.strftime('%Y%m%d-%H%M%S')}_{sid}.log")

    def _run_fullscreen(self):
        """全屏会话入口（CBHCLI_UI=fullscreen）"""
        import asyncio

        from cbhcli_pkg.core.input_box import CHAT_INPUT_STYLE_DICT
        from cbhcli_pkg.core.ui.shell import FullScreenUI

        ui = FullScreenUI(
            status_provider=self._chat_input._build_toolbar,
            key_bindings=self._chat_input._bindings,
            completer=self._chat_input._completer,
            style_dict=CHAT_INPUT_STYLE_DICT,
        )
        ui.on_interrupt = lambda: self._fs_on_interrupt(ui)
        self._fs_ui = ui
        try:
            asyncio.run(self._fs_main(ui))
        finally:
            self._fs_ui = None

    def _fs_on_interrupt(self, ui):
        """全屏模式的 Ctrl+C（契约 K-17）

        - 请求进行中：协作式中止 + 中断当前工具；
        - 空闲：清空输入并打印中断提示（与 K-09 一致）。

        v5.3.1（QQ移植）：有正在运行的 QQ Bot 任务时，Ctrl+C 同样请求
        中断它（QQ 回调 handler 与 CLI 共享 _qq_interrupt 事件，置位后
        其 abort 检查点即抛 KeyboardInterrupt）——与主循环的
        _request_interrupt_qq 语义保持一致。
        """
        if os.environ.get("CBHCLI_FS_DEBUG"):
            print(f"[fs] interrupt busy={ui.busy}", file=sys.stderr, flush=True)
        if ui.busy:
            handler = getattr(self, "_current_ai_handler", None)
            if handler is not None:
                try:
                    handler.abort()
                except Exception:
                    pass
            try:
                self.tool_executor.interrupt_current()
            except Exception:
                pass
            # 若本条 CLI 请求正阻塞等待会话锁（QQ 任务运行中），
            # Ctrl+C 同时请求中断 QQ 任务，使其尽快让出锁
            self._request_interrupt_qq()
        else:
            # 空闲时 Ctrl+C 也可中断后台运行的 QQ Bot 任务
            if self._request_interrupt_qq():
                ui.invalidate()
                return
            try:
                ui.buffer.reset()
            except Exception:
                pass
            print(f"\n\n{C_DIM}操作被中断。输入 'quit' 退出。{C_RESET}")
        ui.invalidate()

    async def _fs_main(self, ui):
        """全屏主循环：UI 在事件循环，请求/命令在工作线程"""
        import asyncio

        from cbhcli_pkg.core import prompt_utils
        from cbhcli_pkg.core.ui.shell import set_active_ui

        loop = asyncio.get_running_loop()
        ui.install_sink()
        set_active_ui(ui)
        # transcript（S-11）：--no-save 时关闭
        try:
            if getattr(self, "autosave_history", True):
                ui.start_transcript(self._transcript_path())
        except Exception:
            pass
        # 交互式提问：优先应用内模态（P5b）；SUSPEND 保留为 getpass 等兜底
        prompt_utils.set_modal_hook(ui.ask_text_sync)
        prompt_utils.set_suspend_hook(ui.suspend_run_sync)

        app_task = asyncio.create_task(ui.app.run_async())
        # app 自行退出（Ctrl+D / Esc 等）时唤醒会话循环，避免它永远等输入
        app_task.add_done_callback(lambda _t: ui.close_input())
        try:
            while not ui.app.is_running:
                await asyncio.sleep(0.01)
            try:
                ui.after_start()
            except Exception:
                pass
            self._show_welcome()
            print(f"{C_DIM}提示: 滚轮/右侧滚动条滚动历史；鼠标直接拖动选中，Ctrl+C 复制"
                  f"（无选中时 Ctrl+C 为中断）{C_RESET}")
            await self._fs_session_loop(ui, loop)
        finally:
            ui.close_input()
            try:
                ui.app.exit()
            except Exception:
                pass
            try:
                await asyncio.wait_for(app_task, timeout=5)
            except Exception:
                pass
            prompt_utils.set_modal_hook(None)
            prompt_utils.set_suspend_hook(None)
            set_active_ui(None)
            ui.close_transcript()
            ui.restore_terminal_modes()

            # 退出 dump（D0-09）：--no-save 时不写 transcript、也不 dump
            autosave = bool(getattr(self, "autosave_history", True))
            total = 0
            if autosave:
                try:
                    total = ui.dump_tail(200)
                except Exception:
                    total = 0
            ui.uninstall_sink()
            try:
                if autosave and total > 200:
                    p = ui.transcript_display_path()
                    if p:
                        sys.stdout.write(
                            f"--- 以上为最近 200 行，完整记录: {p} ---\n")
                    else:
                        sys.stdout.write("--- 以上为最近 200 行 ---\n")
                sys.stdout.write("\n再见!\n")
                sys.stdout.flush()
            except Exception:
                print("\n再见!")

    async def _fs_session_loop(self, ui, loop):
        """会话循环（原 `_run_inner` 的异步版）"""
        import asyncio

        while True:
            text = await ui.wait_input()
            if text is None:
                return
            if text.lower() == "quit":
                return

            ui.set_busy(True)
            try:
                self._print_user_input(text)

                is_command, output = await loop.run_in_executor(
                    None, self.command_parser.execute, text)
                if is_command or output:
                    if output:
                        print(f"\n{output}\n")
                    continue

                if self.llm_client and self.session:
                    try:
                        from cbhcli_pkg.auth import require_login
                        if not require_login("cli", interactive=False):
                            self._print_login_hint()
                            continue
                    except Exception:
                        pass
                    await loop.run_in_executor(
                        None, self._handle_ai_request, text)
                else:
                    print(f"\n{C_DIM}当前Agent未配置模型。"
                          f"请使用 /model 命令配置模型。{C_RESET}")
            except KeyboardInterrupt:
                # v5.3.1（QQ移植）：QQ 任务运行中时，Ctrl+C 优先用于中断 QQ 任务
                if self._request_interrupt_qq():
                    continue
                print(f"\n\n{C_DIM}操作被中断。输入 'quit' 退出。{C_RESET}")
            except Exception as e:
                print(f"\n错误: {str(e)}{C_RESET}")
            finally:
                ui.set_busy(False)

    def _autosave_session(self):
        """每轮对话结束自动保存会话到 history（v5.2.6）

        同 session_id 幂等覆盖同一文件，多次保存不产生重复文件。
        覆盖场景：正常回复完成、Ctrl+C 中断（process_request 内部已捕获）、
        请求异常等--应用崩溃/kill/关终端时最多丢正在生成的当前轮。

        v5.4.0：落盘成功后同步上报审计快照（管理端完整查看会话内容）。
        """
        if not self.autosave_history:
            return
        try:
            if getattr(self, "session", None) and getattr(self, "session_history", None) \
                    and len(self.session.messages) > 1:
                # v5.3.1+（问题7）：记录工作空间（当前目录），供 Web 按路径分类
                saved_path = self.session_history.save_session(
                    self.session.get_context_messages(), self.session.id,
                    workspace=os.getcwd(),
                    display_messages=self.session.get_display_messages())
                # v5.4.0：审计快照上报（读刚落盘的文件；reporter 内部去重+异步）
                if saved_path:
                    try:
                        from cbhcli_pkg.auth import report_snapshot_file
                        report_snapshot_file(
                            saved_path,
                            agent=self.current_agent_name or "main",
                            session_id=self.session.id)
                    except Exception:
                        pass
        except Exception:
            pass  # 保存失败不影响对话

    def _print_login_hint(self):
        """未登录/凭据失效时打印引导（CLI 发消息拦截版，v5.4.0）"""
        try:
            from cbhcli_pkg.auth import guide
            from cbhcli_pkg.auth.guard import get_last_reason
            reason = get_last_reason()
            if reason in ("expired", "expired_offline", "invalid",
                          "strict_offline"):
                print("\n" + guide.expired_hint_text("cli") + "\n")
            elif reason == "disabled":
                print(f"\n🔐 {guide.error_guide('disabled', 'cli')}\n")
            else:
                print("\n" + guide.login_hint_text("cli") + "\n")
        except Exception:
            print("\n🔐 未登录 — 输入 /login 登录，或运行 cbhcli login\n")

    def _handle_ai_request(self, user_input: str):
        """处理AI请求 - 委托给AIHandler

        v5.3.1：CLI 与 QQ Bot 共享同一会话，AI 请求全程持有会话锁串行执行
        （获取在 run() 主循环中完成，见 _acquire_session_cli）
        """
        # v5.3.1：确保拿到会话锁（run() 已提示等待，这里二次防御获取）
        self._acquire_session_cli()
        try:
            self._handle_ai_request_locked(user_input)
        finally:
            self._session_lock.release()

    def _handle_ai_request_locked(self, user_input: str):
        """处理AI请求（调用方必须已持有会话锁）"""
        # 检查上下文压缩
        self._check_and_compress_context()

        # UserPromptSubmit 钩子：stdout 追加为用户上下文（如 git 分支状态）
        if getattr(self, "hook_manager", None) and \
                self.hook_manager.has_hooks("UserPromptSubmit"):
            decision = self.hook_manager.run_simple(
                "UserPromptSubmit",
                extra_args={"prompt": user_input},
                session_id=self.session.id if self.session else "")
            extra = decision.merged_output()
            if extra:
                user_input = f"{user_input}\n\n[钩子补充上下文]\n{extra}"
            for warn in decision.warnings:
                print(f"{C_DIM}⚠️ 钩子: {warn}{C_RESET}")

        # 创建AI处理器
        handler = AIHandler(
            self.llm_client,
            self.session,
            self.tool_executor,
            self.token_counter
        )
        # 暴露给全屏模式的 Ctrl+C（K-17：协作式中止）
        self._current_ai_handler = handler

        # 注入子Agent调度器
        handler.subagent_scheduler = self.subagent_scheduler
        handler.agent_name = self.current_agent_name or "main"

        # 注入备用主模型列表
        from cbhcli_pkg.config.global_config import GlobalConfig
        gc = GlobalConfig()
        handler.fallback_models = gc.get_fallback_models()

        # 注入上下文压缩相关组件（用于 ReAct 循环内自动压缩）
        handler.context_compressor = self.context_compressor
        handler.context_window = self.context_window
        handler.auto_compress = (
            self.current_agent_config.auto_compress
            if self.current_agent_config else True
        )

        # 设置记忆更新回调
        handler.on_memory_update(self._update_memory)

        # v5.3.1+（问题6）：通知 Web 侧"该 CLI 会话运行中"，并按 30s 心跳
        # 保活，结束时发 idle。全部静默失败，不影响对话。
        from cbhcli_pkg.core import web_notify
        _hb_stop = threading.Event()
        _agent = self.current_agent_name or "main"
        _sid = self.session.id if self.session else ""
        _title = ""
        if _sid:
            _title = (web_notify.session_title_of(self.session)
                      or user_input[:50])
            web_notify.notify_web_async(
                _agent, _sid, "running", workspace=os.getcwd(),
                title=_title)

            def _heartbeat():
                while not _hb_stop.wait(30):
                    web_notify.notify_web(_agent, _sid, "running",
                                          workspace=os.getcwd())
            threading.Thread(target=_heartbeat, daemon=True).start()

        # v5.4.0（认证系统）：审计上报（状态 running + 轮开始事件）。
        # 与 web_notify 职责分离，独立 try/except，静默失败。
        try:
            from cbhcli_pkg.auth import get_reporter
            _rep = get_reporter()
            if _sid:
                _rep.report_status(_sid, agent=_agent, title=_title,
                                   workspace=os.getcwd(), status="running",
                                   surface=getattr(self, "surface", "cli"))
                _rep.report_event("session_round_start", session_id=_sid,
                                  prompt=user_input[:2000])
        except Exception:
            pass

        try:
            # 处理请求
            handler.process_request(user_input)

            # Stop 钩子：AI 回复完成后触发（通知/自动保存等）
            if getattr(self, "hook_manager", None) and \
                    self.hook_manager.has_hooks("Stop"):
                decision = self.hook_manager.run_simple(
                    "Stop", session_id=self.session.id if self.session else "")
                for line in decision.outputs:
                    print(f"{C_DIM}[hook:Stop] {line}{C_RESET}")
                for warn in decision.warnings:
                    print(f"{C_DIM}⚠️ 钩子: {warn}{C_RESET}")
        finally:
            self._current_ai_handler = None
            # 每轮对话结束自动保存（v5.2.6）：正常/中断/异常出口统一落盘，
            # 应用崩溃或被 kill 时最多丢失正在生成的当前轮
            self._autosave_session()
            # v5.3.1+：通知 Web 本轮结束（停止心跳 + idle）。
            # 必须【同步】发送：exec/quit 等场景进程随即退出，
            # 守护线程会被杀死导致 idle 通知丢失、徽标卡在"运行中"
            _hb_stop.set()
            if _sid:
                web_notify.notify_web(_agent, _sid, "idle",
                                      workspace=os.getcwd())
            # v5.4.0（认证系统）：审计状态 idle + 轮结束事件。
            # 同样必须同步入队（reporter 队列在 stop()/atexit 时同步 flush）
            try:
                from cbhcli_pkg.auth import get_reporter
                if _sid:
                    _rep2 = get_reporter()
                    _rep2.report_status(_sid, agent=_agent, status="idle",
                                        surface=getattr(self, "surface", "cli"))
                    _rep2.report_event("session_round_complete",
                                       session_id=_sid)
            except Exception:
                pass
    
    def _update_memory(self, user_input: str, ai_response: str):
        """更新记忆回调 - 仅用于保存会话历史
        
        memory.md 只保存用户明确要求记录的长期记忆。
        对话历史自动保存到 history 文件夹。
        """
        pass  # 会话历史在 _reset_session 时自动保存
    
    # 权限模式在欢迎面板中的圆点颜色（ANSI）
    _MODE_ANSI = {
        "readonly": "\033[94m",   # 亮蓝
        "standard": "\033[92m",   # 亮绿
        "auto": "\033[93m",       # 亮黄
        "yolo": "\033[91m",       # 亮红
    }

    def _show_welcome(self):
        """显示欢迎信息（ASCII 艺术字 + 信息面板）

        全部使用宽度安全的字符（█/╗/● 等宽1字符），动态内容用
        text_width.display_width（字素簇感知）计算补齐，杜绝 emoji
        宽度歧义导致的边框错位。
        """
        from cbhcli_pkg import __version__
        from cbhcli_pkg.core.text_width import display_width as _dw

        # CBHCLI 艺术字（46 列宽，纯宽1字符）
        art = [
            " ██████╗██████╗ ██╗  ██╗ ██████╗██╗     ██╗",
            "██╔════╝██╔══██╗██║  ██║██╔════╝██║     ██║",
            "██║     ██████╔╝███████║██║     ██║     ██║",
            "██║     ██╔══██╗██╔══██║██║     ██║     ██║",
            "╚██████╗██████╔╝██║  ██║╚██████╗███████╗██║",
            " ╚═════╝╚═════╝ ╚═╝  ╚═╝ ╚═════╝╚══════╝╚═╝",
        ]
        C_ART = "\033[96m"      # 亮青
        C_TXT = "\033[97m"      # 亮白
        C_VAL = "\033[36m"      # 青

        agent = self.current_agent_name or "main"
        model_name = ""
        # 显示配置名称（同一模型 ID 可配置多份不同参数，需按配置名区分）
        if self.llm_client and hasattr(self.llm_client, 'config_name'):
            model_name = self.llm_client.config_name
        elif self.llm_client and hasattr(self.llm_client, 'model_name'):
            model_name = self.llm_client.model_name
        elif self.current_agent_config and self.current_agent_config.primary_model:
            model_name = self.current_agent_config.primary_model
        mode = self.permission_engine.mode \
            if getattr(self, "permission_engine", None) else "standard"
        mode_meta = MODE_META[mode]
        mode_ansi = self._MODE_ANSI.get(mode, "")

        # 信息行（分段着色；纯文本部分用于宽度计算）
        info1 = [(f"v{__version__} · AI 驱动的终端助手", C_DIM)]
        info2 = [("Agent ", C_DIM), (agent, C_VAL),
                 ("  │  模型 ", C_DIM), (model_name or "未配置", C_VAL),
                 ("  │  权限 ", C_DIM), ("●", mode_ansi),
                 (f" {mode_meta['label']}", C_TXT)]
        info3 = [("quit 退出 · /help 帮助 · Shift+Tab 切换权限模式", C_DIM)]

        # v5.4.0（认证系统）：登录状态行（已登录显示身份，未登录显示引导）。
        # 注意：方框内不使用 emoji——部分终端（xterm.js）emoji 渲染宽度与
        # wcwidth 模型不一致（实测 1 列），会导致该行右侧边框错位 1 格；
        # 统一用宽度安全字符 ●（U+25CF，宽度恒为 1）。
        info4 = []
        try:
            from cbhcli_pkg.auth import auth_status, guide as _auth_guide
            st = auth_status()
            if st.get("logged_in"):
                _u = st.get("user") or {}
                _name = _u.get("display_name") or _u.get("name") or "?"
                _exp = st.get("expires_at")
                _exp_text = "永久" if not _exp else _auth_guide.format_expiry(_exp)
                info4 = [(f"● {_name} @ {st.get('server', '')}", C_VAL),
                         (f"（{_exp_text}）", C_DIM)]
            else:
                info4 = [("● 未登录 — 输入 /login 登录，或运行 cbhcli login",
                          "\033[93m")]
        except Exception:
            info4 = []

        # 内容宽度 = 艺术字、信息行中最宽者
        def _segs_width(segs):
            return _dw("".join(t for t, _ in segs))

        content_w = max(
            max(_dw(line) for line in art),
            _segs_width(info1), _segs_width(info2), _segs_width(info3),
            _segs_width(info4) if info4 else 0,
        )
        content_w = min(content_w, self._get_terminal_width() - 6)

        def _row(segments, color: str = "") -> str:
            body_plain = "".join(t for t, _ in segments)
            pad = max(0, content_w - _dw(body_plain))
            body = "".join(
                f"{c}{t}{C_RESET}" if c else t for t, c in segments)
            return f"{C_SEP}│{C_RESET} {body}{' ' * pad} {C_SEP}│{C_RESET}"

        border = "─" * (content_w + 2)
        print(f"\n{C_SEP}╭{border}╮{C_RESET}")
        for line in art:
            print(_row([(line, C_ART)]))
        print(_row([("", "")]))  # 空行
        print(_row(info1))
        print(_row(info2))
        print(_row(info3))
        if info4:
            print(_row(info4))
        print(f"{C_SEP}╰{border}╯{C_RESET}\n")
    
    @staticmethod
    def _get_terminal_width() -> int:
        """获取渲染可用宽度（v5.5.1：全屏下为主区宽度 = 终端列数 − 2）

        欢迎面板等方框类输出若按终端满宽计算，最右 1~2 列会被主区折到
        下一行左侧，导致边框错位（用户反馈"文字输出渲染窗口大小不对"）。
        """
        try:
            from cbhcli_pkg.core.text_width import render_width
            return render_width(0)
        except Exception:
            pass
        try:
            return os.get_terminal_size().columns
        except (ValueError, OSError):
            return 80
    
    def _get_input(self) -> str:
        """获取用户输入（带输入框）"""
        return self._chat_input.prompt()
    
    @staticmethod
    def _display_width(text: str) -> int:
        """计算文本显示宽度（中文占2，英文占1）"""
        try:
            from wcwidth import wcswidth
            w = wcswidth(text)
            return w if w >= 0 else len(text)
        except ImportError:
            return len(text)
    
    def _print_user_input(self, user_input: str):
        """打印用户输入回显（提交后高亮显示）"""
        self._chat_input.print_user_echo(user_input)
