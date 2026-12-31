# utils/orchestrator.py
from typing import List, Dict, Any
import time
from utils.document_store import DocumentStore
from utils.embeddings import as_question, embed_texts
from utils.hybrid_search import merge_by_rank
from concurrent.futures import ThreadPoolExecutor
import threading
from utils.collection_strategy import smart_collection_selection, COLLECTION_STRATEGY
from utils.tools import create_fda_tools

PRODUCT_LIMIT = 5   # 제품 질문: 컬렉션마다 찾는 글 수
GENERAL_LIMIT = 20  # 일반 질문: 고른 컬렉션 전체에서 벡터와 BM25가 각각 찾는 글 수


# ============================================================
# 🚀 Phase 1 최적화: 싱글톤 패턴으로 재사용
# ============================================================

class GlobalServices:
    """전역 서비스 싱글톤 - 한 번만 초기화"""
    _instance = None
    _lock = threading.Lock()
    
    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance
    
    def initialize(self):
        """서버 시작 시 한 번만 호출"""
        if self._initialized:
            return
        
        with self._lock:
            if not self._initialized:
                print("🔧 전역 서비스 초기화 중...")
                
                # 규정 자료 DB 연결, 키워드 검색 준비 (한 번만)
                self.store = DocumentStore()
                print(f"✅ 규정 자료 {sum(map(len, self.store.documents.values()))}개 준비 완료 (벡터: {self.store.model})")
                
                # FDA Tools (한 번만 생성 - 모든 FDAAgent가 공유)
                print("🔧 FDA Tools 생성 중...")
                self.fda_tools = create_fda_tools(self.store)
                print(f"✅ FDA Tools 생성 완료 ({len(self.fda_tools)}개 도구)")

                self._initialized = True
                print("✅ 전역 서비스 초기화 완료!\n")
    
    @property
    def is_initialized(self):
        return self._initialized


# 전역 인스턴스 생성
_global_services = GlobalServices()


class SimpleOrchestrator:
    """순수 검색 전용 오케스트레이터 - 하이브리드 검색 지원 (벡터 + BM25)"""
    
    def __init__(self):
        # 전역 서비스 초기화 (처음 한 번만 실행됨)
        _global_services.initialize()
        
        # 전역 서비스 참조 (복사 아님!)
        self.store = _global_services.store
        self.fda_tools = _global_services.fda_tools
        
        # 스레드 풀은 인스턴스별 (가볍기 때문)
        self.executor = ThreadPoolExecutor(max_workers=10)
        
        print("✅ Orchestrator 초기화 완료 (검색 DB + FDA Tools 재사용)")
    
    def parallel_search(self, query: str, collections: List[str], decomposition: dict = None) -> Dict[str, Any]:
        """
        - 제품 질문(decomposition 있음): 컬렉션마다 벡터 검색만 하고 실제 유사도를 점수로 쓴다
        - 일반 질문: 고른 컬렉션 전체에서 벡터 검색과 BM25 순위를 하나씩 만든다
        
        검색에 실패하면 오류를 그대로 올린다. 넘어가면 자료 없이 답하게 된다.
        """
        start_time = time.time()
        print(f"\n🔍 검색 문장: {query[:100]}")
        
        limit = PRODUCT_LIMIT if decomposition else GENERAL_LIMIT
        question = as_question(query)
        
        # 제품 질문의 수입경보는 안내문 없이 찾는다. 붙이면 필요한 경보를 놓친다
        alerts_apart = bool(decomposition) and question != query
        vectors = embed_texts([question, query] if alerts_apart else [question])
        
        futures = {}
        for collection in collections:
            vector = vectors[-1] if collection == 'dwpe' else vectors[0]
            futures[collection] = self.executor.submit(self.store.vector_search, collection, vector, limit)
        
        by_vector = []
        for collection, future in futures.items():
            by_vector += [{**r, 'collection': collection} for r in future.result(timeout=15)]
        # 따로 찾은 경보는 점수를 다른 글과 비교할 수 없어 뒤에 둔다. 관련 경보 2개는 _select_product_sources가 챙긴다
        by_vector.sort(key=lambda r: (alerts_apart and r['collection'] == 'dwpe', -r['score']))
        
        rankings = [by_vector]
        if not decomposition:
            rankings = [by_vector[:limit], self.store.keyword_search(collections, query, limit)]
        return {"search_time": time.time() - start_time, "rankings": rankings}
    
    def merge_and_rank(self, parallel_results: dict) -> List[Dict]:
        """검색 결과를 답변에 쓸 순서로 정리한다"""
        rankings = parallel_results['rankings']
        results = rankings[0] if len(rankings) == 1 else merge_by_rank(rankings)
        
        final = []
        for r in results:
            info = COLLECTION_STRATEGY.get(r['collection'], {})
            final.append({
                "collection": r['collection'],
                "collection_role": info.get('role', ''),
                "collection_desc": info.get('description', ''),
                "score": r['score'],
                "text": r['text'][:5000],
                "title": r['title'],
                "url": r['url']
            })
        
        print(f"📊 검색 결과 {len(final)}개, 상위 8개: {[r['collection'] for r in final[:8]]}")
        return final
    
    def determine_collections(self, decomposition: dict) -> List[str]:
        """순수 검색 기능: 제품 특성에 따른 컬렉션 선택"""
        return smart_collection_selection(decomposition)
    
    def __del__(self):
        """소멸자에서 스레드 풀 정리"""
        if hasattr(self, 'executor'):
            self.executor.shutdown(wait=False)


# ============================================================
# 🚀 서버 시작 시 호출할 초기화 함수
# ============================================================

def initialize_global_services():
    """
    main.py에서 서버 시작 시 한 번만 호출
    
    Usage in main.py:
        from utils.orchestrator import initialize_global_services
        
        @app.on_event("startup")
        async def startup_event():
            initialize_global_services()
    """
    _global_services.initialize()