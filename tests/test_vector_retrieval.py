import copy
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from backend import ai_extraction as ai


class VectorRetrievalTests(unittest.TestCase):
    def settings(self):
        return SimpleNamespace(embedding_model='model-new',embedding_dimensions=2,llm_base_url='http://model/v1',llm_api_key='secret',llm_timeout_seconds=1)

    def test_model_or_text_change_rebuilds_cached_vectors(self):
        settings=self.settings()
        chunks=[{'chunk_id':'one','content':'changed text','embedding':[1.,0.],
                 'embedding_model':'model-old','embedding_text_hash':'old'}]
        with patch.object(ai,'get_settings',return_value=settings),patch.object(ai,'_call_embeddings',side_effect=lambda texts:[[1.,0.] for _ in texts]) as embed,patch.object(ai,'_save_chunk_embeddings'):
            result,warning=ai._semantic_chunks(chunks,'question')
        self.assertIsNone(warning)
        self.assertTrue(any('changed text' in c.args[0] for c in embed.call_args_list))
        self.assertEqual(chunks[0]['embedding_model'],'model-new')

    def test_valid_cached_vectors_reused_but_wrong_dimension_rebuilt(self):
        settings=self.settings()
        with patch.object(ai,'get_settings',return_value=settings),patch.object(ai,'_call_embeddings',side_effect=lambda texts:[[1.,0.] for _ in texts]),patch.object(ai,'_save_chunk_embeddings'):
            chunks=[{'chunk_id':'one','content':'same text'}]
            ai._semantic_chunks(chunks,'first')
        with patch.object(ai,'get_settings',return_value=settings),patch.object(ai,'_call_embeddings',return_value=[[1.,0.]]) as embed,patch.object(ai,'_save_chunk_embeddings'):
            ai._semantic_chunks(chunks,'second')
        self.assertEqual(embed.call_count,1)
        self.assertEqual(embed.call_args.args[0],['second'])
        chunks[0]['embedding']=[1.]
        with patch.object(ai,'get_settings',return_value=settings),patch.object(ai,'_call_embeddings',side_effect=lambda texts:[[1.,0.] for _ in texts]) as embed,patch.object(ai,'_save_chunk_embeddings'):
            ai._semantic_chunks(chunks,'third')
        self.assertTrue(any('same text' in c.args[0] for c in embed.call_args_list))

    def test_nonfinite_zero_and_wrong_dimension_responses_are_rejected(self):
        class Response:
            def __init__(self,vector): self.vector=vector
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def read(self): return json.dumps({'data':[{'index':0,'embedding':self.vector}]}).encode()
        for vector in ([float('nan'),1.],[0.,0.],[1.]):
            with self.subTest(vector=vector),patch.object(ai,'get_settings',return_value=self.settings()),patch.object(ai.urllib.request,'urlopen',return_value=Response(vector)):
                with self.assertRaises(RuntimeError):ai._call_embeddings(['text'])

    def test_service_failure_preserves_lexical_fallback(self):
        chunks=[{'chunk_id':'one','content':'knowledge graph'}]
        with patch.object(ai,'get_settings',return_value=self.settings()),patch.object(ai,'_call_embeddings',side_effect=RuntimeError('模型未安装')):
            found,warning=ai._semantic_chunks(chunks,'knowledge')
        self.assertEqual(found,chunks)
        self.assertIn('模型未安装',warning)

    def test_cache_write_failure_does_not_discard_semantic_results(self):
        from neo4j.exceptions import ServiceUnavailable
        chunks=[{'chunk_id':'one','content':'资料'}]
        with patch.object(ai,'get_settings',return_value=self.settings()),patch.object(ai,'_call_embeddings',return_value=[[1.,0.]]),patch.object(ai,'_save_chunk_embeddings',side_effect=ServiceUnavailable('offline')):
            found,warning=ai._semantic_chunks(chunks,'question')
        self.assertEqual(found,chunks)
        self.assertEqual(chunks[0]['embedding'],[1.,0.])
        self.assertIn('缓存',warning)
        self.assertNotIn('关键词',warning)
