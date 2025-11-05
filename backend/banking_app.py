# import urllib.parse
import uuid
import random
from datetime import datetime
import json
import time
from dateutil.relativedelta import relativedelta
# from sqlalchemy import create_engine
from sqlalchemy.pool import QueuePool

from flask import Flask, jsonify, request
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from dotenv import load_dotenv
from langchain_openai import AzureOpenAIEmbeddings, AzureChatOpenAI
from langchain_community.vectorstores.utils import DistanceStrategy
from langchain_sqlserver import SQLServer_VectorStore
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from langgraph.store.memory import InMemoryStore
from shared.connection_manager import sqlalchemy_connection_creator, connection_manager
from shared.utils import get_user_id
import requests  # For calling analytics service
from langgraph.prebuilt import create_react_agent
from shared.utils import _serialize_messages
from init_data import check_and_ingest_data
# Load Environment variables and initialize app
import os
load_dotenv(override=True)

app = Flask(__name__)
CORS(app)
global fixed_user_id
fixed_user_id = get_user_id()  # For simplicity, using a fixed user ID

# --- Azure OpenAI Configuration ---
AZURE_OPENAI_KEY = os.getenv("AZURE_OPENAI_KEY")
AZURE_OPENAI_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT")
AZURE_OPENAI_DEPLOYMENT = os.getenv("AZURE_OPENAI_DEPLOYMENT")
AZURE_OPENAI_EMBEDDING_DEPLOYMENT = os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT")

# Analytics service URL
ANALYTICS_SERVICE_URL = "http://127.0.0.1:5002"

if not all([AZURE_OPENAI_KEY, AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_DEPLOYMENT, AZURE_OPENAI_EMBEDDING_DEPLOYMENT]):
    print("⚠️  Warning: One or more Azure OpenAI environment variables are not set.")
    ai_client = None
    embeddings_client = None
else:
    ai_client = AzureChatOpenAI(
        azure_endpoint=AZURE_OPENAI_ENDPOINT,
        api_version="2024-10-21",
        api_key=AZURE_OPENAI_KEY,
        azure_deployment=AZURE_OPENAI_DEPLOYMENT 
    )
    embeddings_client = AzureOpenAIEmbeddings(
        azure_deployment=AZURE_OPENAI_EMBEDDING_DEPLOYMENT,
        openai_api_version="2024-10-21",
        azure_endpoint=AZURE_OPENAI_ENDPOINT,
        api_key=AZURE_OPENAI_KEY,
    )

# Database configuration for Azure SQL (banking data)
app.config['SQLALCHEMY_DATABASE_URI'] = "mssql+pyodbc://"
app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
    'creator': sqlalchemy_connection_creator,
    'poolclass': QueuePool,
    'pool_size': 5,
    'max_overflow': 10,
    'pool_pre_ping': True,
    'pool_recycle': 3600,
    'pool_reset_on_return': 'rollback'
}
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

connection_string = os.getenv('FABRIC_SQL_CONNECTION_URL_AGENTIC')

connection_url = f"mssql+pyodbc:///?odbc_connect={connection_string}"

vector_store = None
if embeddings_client:
    vector_store = SQLServer_VectorStore(
        connection_string=connection_url,
        table_name="DocsChunks_Embeddings",
        embedding_function=embeddings_client,
        embedding_length=1536,
        distance_strategy=DistanceStrategy.COSINE,
    )

def to_dict_helper(instance):
    d = {}
    for column in instance.__table__.columns:
        value = getattr(instance, column.name)
        if isinstance(value, datetime):
            d[column.name] = value.isoformat()
        else:
            d[column.name] = value
    return d

from langgraph.checkpoint.memory import MemorySaver
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from collections import defaultdict

def reconstruct_messages_from_history(history_data):
    """Converts DB history into LangChain message objects, sorted by trace_id and message order."""
    messages = []
    print("Reconstructing messages from history data:", history_data)
    
    if not history_data:
        return MemorySaver(), []
    
    # Group messages by trace_id
    traces = defaultdict(list)
    for msg_data in history_data:
        trace_id = msg_data.get('trace_id')
        if trace_id:
            traces[trace_id].append(msg_data)
    
    # Sort trace_ids chronologically
    sorted_trace_ids = sorted(traces.keys())
    
    # Process each trace in chronological order
    for trace_id in sorted_trace_ids:
        trace_messages = traces[trace_id]
        
        # Sort messages within each trace by message type priority
        message_priority = {
            'human': 1,
            'ai': 2
        }
        
        trace_messages.sort(key=lambda x: (
            message_priority.get(x.get('message_type'), 5),
            x.get('trace_end', ''),
        ))
        
        # Convert to LangChain message objects
        for msg_data in trace_messages:
            try:
                message_type = msg_data.get('message_type')
                content = msg_data.get('content', '')
                
                if message_type == 'human':
                    messages.append(HumanMessage(content=content))
                elif message_type == 'ai':
                    messages.append(AIMessage(content=content))
                
            except Exception as e:
                print(f"Error processing message in trace {trace_id}: {e}")
                continue
    
    print(f"Reconstructed {len(messages)} messages from {len(sorted_trace_ids)} traces")
    
    # Return both the memory saver and the historical messages
    return MemorySaver(), messages

# Football Database Models
# Note: Using original table names for database compatibility
# User model represents Football Teams
class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.String(255), primary_key=True, default=lambda: f"team_{uuid.uuid4()}")
    name = db.Column(db.String(255), nullable=False)  # Team name
    email = db.Column(db.String(255), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    accounts = db.relationship('Account', backref='user', lazy=True)

    def to_dict(self):
        return to_dict_helper(self)

# Account model represents Football Players
class Account(db.Model):
    __tablename__ = 'accounts'
    id = db.Column(db.String(255), primary_key=True, default=lambda: f"player_{uuid.uuid4()}")
    user_id = db.Column(db.String(255), db.ForeignKey('users.id'), nullable=False)  # Team ID
    account_number = db.Column(db.String(255), unique=True, nullable=False, default=lambda: str(uuid.uuid4().int)[:12])  # Jersey number
    account_type = db.Column(db.String(50), nullable=False)  # Position (GK, DEF, MID, FWD)
    balance = db.Column(db.Float, nullable=False)  # Market value in millions
    name = db.Column(db.String(255), nullable=False)  # Player name
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return to_dict_helper(self)

# Transaction model represents Player Transfers and Match Events
class Transaction(db.Model):
    __tablename__ = 'transactions'
    id = db.Column(db.String(255), primary_key=True, default=lambda: f"txn_{uuid.uuid4()}")
    from_account_id = db.Column(db.String(255), db.ForeignKey('accounts.id'))  # Player ID
    to_account_id = db.Column(db.String(255), db.ForeignKey('accounts.id'))
    amount = db.Column(db.Float, nullable=False)  # Transfer fee or event count
    type = db.Column(db.String(50), nullable=False)  # transfer, loan, match_event
    description = db.Column(db.String(255))
    category = db.Column(db.String(255))  # Transfer In/Out, Goal, Assist, Card
    status = db.Column(db.String(50), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return to_dict_helper(self)

# Analytics Service Integration
def call_analytics_service(endpoint, method='POST', data=None):
    """Helper function to call analytics service"""
    try:
        url = f"{ANALYTICS_SERVICE_URL}/api/{endpoint}"
        if method == 'POST':
            response = requests.post(url, json=data, timeout=5)
        else:
            response = requests.get(url, timeout=5)
        return response.json() if response.status_code < 400 else None
    except Exception as e:
        print(f"Analytics service call failed: {e}")
        return None


# AI Chatbot Tool Definitions for Football
def get_team_players(team_id: str = fixed_user_id) -> str:
    """Retrieves all players for a given team."""
    try:
        players = Account.query.filter_by(user_id=team_id).all()
        if not players:
            return "No players found for this team."
        return json.dumps([
            {
                "name": player.name,
                "position": player.account_type,
                "jersey_number": player.account_number,
                "market_value_millions": player.balance
            }
            for player in players
        ])
    except Exception as e:
        return f"Error retrieving players: {str(e)}"

def get_player_statistics(team_id: str = fixed_user_id, time_period: str = 'this season', player_name: str = None) -> str:
    """Provides statistics for players including goals, assists, and cards. Can be filtered by time period and specific player."""
    try:
        # Query for match events (goals, assists, cards)
        query = db.session.query(
            Transaction.category,
            db.func.sum(Transaction.amount).label('total_count')
        ).filter(
            Transaction.type == 'match_event'
        )

        if player_name:
            player = Account.query.filter_by(user_id=team_id, name=player_name).first()
            if not player:
                return json.dumps({"status": "error", "message": f"Player '{player_name}' not found."})
            query = query.filter(Transaction.from_account_id == player.id)
        else:
            team_players = Account.query.filter_by(user_id=team_id).all()
            player_ids = [p.id for p in team_players]
            query = query.filter(Transaction.from_account_id.in_(player_ids))

        end_date = datetime.utcnow()
        if 'last 6 months' in time_period.lower():
            start_date = end_date - relativedelta(months=6)
        elif 'this year' in time_period.lower() or 'this season' in time_period.lower():
            start_date = end_date.replace(month=1, day=1, hour=0, minute=0, second=0)
        else:
            start_date = end_date.replace(day=1, hour=0, minute=0, second=0)

        query = query.filter(Transaction.created_at.between(start_date, end_date))
        results = query.group_by(Transaction.category).order_by(db.func.sum(Transaction.amount).desc()).all()

        stats_details = {
            "period": time_period,
            "player_filter": player_name or "All Players",
            "statistics": [{"event_type": r.category, "count": int(r.total_count)} for r in results]
        }

        if not results:
            return json.dumps({"status": "success", "summary": f"No statistics found for the period '{time_period}' for '{player_name or 'All Players'}'."})

        return json.dumps({"status": "success", "summary": stats_details})
    except Exception as e:
        print(f"ERROR in get_player_statistics: {e}")
        return json.dumps({"status": "error", "message": f"An error occurred while generating player statistics."})

def search_support_documents(user_question: str) -> str:
    """Searches the knowledge base for answers to customer support questions using vector search."""
    if not vector_store:
        return "The vector store is not configured."
    try:
        results = vector_store.similarity_search_with_score(user_question, k=3)
        relevant_docs = [doc.page_content for doc, score in results if score < 0.5]
        print("-------------> ", relevant_docs)
        if not relevant_docs:
            return "No relevant support documents found to answer this question."

        context = "\n\n---\n\n".join(relevant_docs)
        return context

    except Exception as e:
        print(f"ERROR in search_support_documents: {e}")
        return "An error occurred while searching for support documents."

def register_new_player(team_id: str = fixed_user_id, position: str = 'MID', name: str = None, market_value: float = 10.0, jersey_number: str = None) -> str:
    """Registers a new player for the team."""
    if not name:
        return json.dumps({"status": "error", "message": "A player name is required."})
    if not jersey_number:
        jersey_number = str(random.randint(1, 99))
    try:
        new_player = Account(
            user_id=team_id,
            account_type=position,
            balance=market_value,
            name=name,
            account_number=jersey_number
        )
        db.session.add(new_player)
        db.session.commit()
        return json.dumps({
            "status": "success",
            "message": f"Successfully registered new {position} player '{name}' with jersey #{jersey_number} and market value £{market_value:.2f}M.",
            "player_id": new_player.id,
            "player_name": new_player.name
        })
    except Exception as e:
        db.session.rollback()
        return f"Error registering player: {str(e)}"

def transfer_player(from_team_id: str = fixed_user_id, player_name: str = None, to_team_name: str = None, transfer_fee: float = 0.0) -> str:
    """Transfers a player to another team."""
    if not player_name or not to_team_name or transfer_fee <= 0:
        return json.dumps({"status": "error", "message": "Missing required transfer details (player name, destination team, transfer fee)."})
    try:
        # Find the player
        player = Account.query.filter_by(user_id=from_team_id, name=player_name).first()
        if not player:
            return json.dumps({"status": "error", "message": f"Player '{player_name}' not found in your team."})

        # Find the destination team
        to_team = User.query.filter_by(name=to_team_name).first()
        if not to_team:
            return json.dumps({"status": "error", "message": f"Team '{to_team_name}' not found."})

        # Create transfer record
        new_transfer = Transaction(
            from_account_id=player.id,
            to_account_id=None,
            amount=transfer_fee,
            type='transfer',
            description=f"Transfer from team to {to_team_name}",
            category='Transfer Out',
            status='completed'
        )

        # Update player's team
        player.user_id = to_team.id

        db.session.add(new_transfer)
        db.session.commit()
        return json.dumps({
            "status": "success",
            "message": f"Successfully transferred {player_name} to {to_team_name} for £{transfer_fee:.2f}M."
        })
    except Exception as e:
        db.session.rollback()
        return f"Error during transfer: {str(e)}"

# Football API Routes (using original endpoint names for compatibility)
@app.route('/api/accounts', methods=['GET', 'POST'])
def handle_accounts():
    """API endpoint for players (accounts = players)"""
    team_id = fixed_user_id
    if request.method == 'GET':
        players = Account.query.filter_by(user_id=team_id).all()
        return jsonify([player.to_dict() for player in players])
    if request.method == 'POST':
        data = request.json
        player_str = register_new_player(
            team_id=team_id,
            position=data.get('account_type', 'MID'),
            name=data.get('name'),
            market_value=data.get('balance', 10.0),
            jersey_number=data.get('account_number')
        )
        return jsonify(json.loads(player_str)), 201

@app.route('/api/transactions', methods=['GET', 'POST'])
def handle_transactions():
    """API endpoint for transfers and match events (transactions = transfers/events)"""
    team_id = fixed_user_id
    if request.method == 'GET':
        players = Account.query.filter_by(user_id=team_id).all()
        player_ids = [p.id for p in players]
        transfers = Transaction.query.filter(
            (Transaction.from_account_id.in_(player_ids)) |
            (Transaction.to_account_id.in_(player_ids))
        ).order_by(Transaction.created_at.desc()).all()
        return jsonify([t.to_dict() for t in transfers])
    if request.method == 'POST':
        data = request.json
        result_str = transfer_player(
            from_team_id=team_id,
            player_name=data.get('from_account_name'),
            to_team_name=data.get('to_account_name'),
            transfer_fee=data.get('amount', 0)
        )
        result = json.loads(result_str)
        status_code = 201 if result.get("status") == "success" else 400
        return jsonify(result), status_code
@app.route('/api/chatbot', methods=['POST'])
def chatbot():
    if not ai_client:
        return jsonify({"error": "Azure OpenAI client is not configured."}), 503

    data = request.json
    messages = data.get("messages", [])
    session_id = data.get("session_id")
    user_id = fixed_user_id
    # session_id_temp = "session_74a4b39c-72d9-4b30-b8b4-f317e4366e1e"
    
    # Fetch chat history from the analytics service
    history_data = call_analytics_service(f"chat/history/{session_id}", method='GET')
    
    # Reconstruct messages and session memory
    session_memory, historical_messages = reconstruct_messages_from_history(history_data)

    
    # Print debugging info
    print("\n--- Context being passed to the agent ---")
    print(f"History data received: {len(history_data) if history_data else 0} messages")
    print(f"Historical messages reconstructed: {len(historical_messages)}")
    for i, msg in enumerate(historical_messages):
        print(f"  {i+1}. [{msg.__class__.__name__}] {msg.content[:50]}...")
    print("-----------------------------------------\n")

    # Extract current user message
    user_message = messages[-1].get("content", "")
    tools = [get_team_players, get_player_statistics,
            search_support_documents, register_new_player,
            transfer_player]

    # Initialize football agent
    banking_agent = create_react_agent(
        model=ai_client,
        tools=tools,
        checkpointer=session_memory,
        prompt="""
        - You are a football team management assistant.
        - You help manage Premier League teams, players, transfers, and statistics.
        - You can use the provided tools to answer questions about players, statistics, transfers, and team information.
        - When discussing market values or transfer fees, use millions (M) as the unit (e.g., £50M).
        - Player positions are: GK (Goalkeeper), DEF (Defender), MID (Midfielder), FWD (Forward).
        - If you were unable to find an answer, inform the user.
        - Do not use your general knowledge to answer questions - use the tools provided.""",
        name = "football_agent_v1"
    )
    
    # Thread config for session management
    thread_config = {"configurable": {"thread_id": session_id}}
    all_messages = historical_messages + [HumanMessage(content=user_message)]

    trace_start_time = time.time()
    response = banking_agent.invoke(
        {"messages": all_messages}, 
        config=thread_config
    )
    end_time = time.time()
    trace_duration = int((end_time - trace_start_time) * 1000)

    print("################### TRACE RESPONSE ######################")
    all_messages = response['messages']
    historical_count = len(historical_messages)
    final_messages = all_messages[historical_count:]

    for msg in final_messages:
        print(f"[{msg.__class__.__name__}] {msg.content}")

    analytics_data = {
        "session_id": session_id,
        "user_id": user_id,
        "messages": _serialize_messages(final_messages),
        "trace_duration": trace_duration,
    }

    # calling analytics service to capture this trace
    call_analytics_service("chat/log-trace", data=analytics_data)
    return jsonify({
        "response": final_messages[-1].content,
        "session_id": session_id,
        "tools_used": []
    })

def initialize_banking_app():
    """Initialize football app when called from combined launcher."""
    with app.app_context():
        db.create_all()
        print("[Football Service] Database tables initialized")