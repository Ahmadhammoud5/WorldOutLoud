import cv2
import numpy as np

class SemanticSearch:
    def __init__(self,db,device='cpu'):
        import open_clip
        import torch
        self.torch,self.db,self.device=torch,db,device
        self.key='ViT-B-32:laion2b_s34b_b79k'
        self.model,_,self.preprocess=open_clip.create_model_and_transforms('ViT-B-32',pretrained='laion2b_s34b_b79k',device=device)
        self.model.eval();self.tokenizer=open_clip.get_tokenizer('ViT-B-32')

    def index(self):
        from PIL import Image
        rows=self.db.connection.execute('SELECT id FROM frames WHERE id NOT IN (SELECT frame_id FROM embeddings WHERE model=?)',(self.key,)).fetchall()
        for row in rows:
            rgb=cv2.cvtColor(self.db.image(row[0]),cv2.COLOR_BGR2RGB)
            with self.torch.no_grad():
                vector=self.model.encode_image(self.preprocess(Image.fromarray(rgb)).unsqueeze(0).to(self.device))
                vector=(vector/vector.norm(dim=-1,keepdim=True)).cpu().numpy().astype('float32').ravel()
            with self.db.connection:
                self.db.connection.execute('INSERT OR REPLACE INTO embeddings VALUES(?,?,?,?)',(row[0],self.key,vector.tobytes(),len(vector)))
        return len(rows)

    def search(self,text,limit=10,start=None,end=None,stream=None):
        if not text.strip() or not 1<=limit<=1000: raise ValueError('Need text and limit in 1..1000')
        with self.torch.no_grad():
            query=self.model.encode_text(self.tokenizer([text]).to(self.device))
            query=(query/query.norm(dim=-1,keepdim=True)).cpu().numpy().ravel()
        clauses,params=['e.model=?'],[self.key]
        for clause,value in [('f.captured_at>=?',start),('f.captured_at<=?',end),('f.stream=?',stream)]:
            if value is not None: clauses.append(clause);params.append(value)
        rows=self.db.connection.execute('SELECT e.frame_id,e.vector FROM embeddings e JOIN frames f ON f.id=e.frame_id WHERE '+' AND '.join(clauses),params)
        scored=[(r[0],float(np.dot(query,np.frombuffer(r[1],np.float32)))) for r in rows]
        return [{'id':fid,'similarity':score} for fid,score in sorted(scored,key=lambda x:(-x[1],x[0]))[:limit]]
