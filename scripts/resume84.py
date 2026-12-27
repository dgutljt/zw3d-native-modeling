"""在单件工序中保存原生 Z3PRT，修正后从最后一个匹配的保存点续建。"""
import argparse
import math
from pathlib import Path
import sys

from assembly import digest, require
from edit_plan import _read, ENCODING
import resume_state84 as state


def _shape(values, done):
    shape=list(map(float,values))
    require(len(shape)==8 and all(map(math.isfinite,shape)) and shape[0].is_integer()
            and shape[0]>=done and shape[1]>0 and all(a<b for a,b in zip(shape[2:5],shape[5:])),
            "保存点的特征数、体积或外形范围异常")
    return shape


class Recovery:
    def __init__(self,job,every=None,source=None):
        self.job=job
        self.total=len(job["steps"])
        self.every=50 if every is None else every
        require(type(self.every) is int and self.every>=0,"--every 需要非负整数")
        self.prior=state.select(Path(source),job) if source is not None else None
        self.done=self.prior["done"] if self.prior else 0
        require(type(self.done) is int and 0<=self.done<self.total and
                (self.done>0 or source is None),"保存点须在尾段之前")
        if self.prior:
            self.shape=_shape(self.prior["snapshot"],self.done)
        self.points=[i for i in range(self.done+1,self.total) if self.every and i%self.every==0]
        self.saved=None

    def preview(self):
        planned="、".join(map(str,self.points[:6])) or "无"
        if len(self.points)>6:planned+=f"… 共 {len(self.points)} 个"
        return (f"复用 {self.done} 步，待建 {self.total-self.done} 步，计划保存点 {planned}。"
                "未启动中望。")

    def macros(self):
        if self.points:
            yield f"#define ZW_SAVE_EVERY {self.every}"
        if self.prior:
            yield f"#define ZW_RESUME_AT {self.done}"
            yield "#define ZW_RESUME_SHAPE {"+",".join(format(x,".17g") for x in self.shape)+"}"

    def prepare(self,run):
        self.input_hash=digest(run/"input.json")
        self.plan_hash=digest(run/"plan.json")
        if self.prior:
            state.stage(self.prior,run/f"continued{self.done}.Z3PRT")

    def check_input(self,run,*,before_open=False):
        require(self.input_hash==digest(run/"input.json") and self.plan_hash==digest(run/"plan.json"),
                "建模期间输入或计划已变化，不能复用")
        if before_open and self.prior:
            copy=state._file(run/f"continued{self.done}.Z3PRT")
            require(digest(copy)==self.prior["sha256"],"续建副本在编译期间已改变")

    def _seal(self,run):
        self.check_input(run)
        if self.saved is None:
            self.saved=state.seal(run,self.job,self.prior) if self.points else []

    def completed(self,run,rows):
        starts=[r for r in rows if r[0]=="building"]
        require(starts==[["building",str(i),str(self.job["steps"][i]["kind"])]
                         for i in range(self.done,self.total)],"实际执行的工序与计划尾段不符")
        reopened=[r for r in rows if r[0]=="resumed"]
        require(len(reopened)==int(bool(self.prior)),"续建重开次数不符")
        if self.prior:
            row=reopened[0]
            require(row[1:2]==[str(self.done)] and rows.index(row)<rows.index(starts[0]),
                    "未在尾段建模前重开指定保存点")
            shape=_shape(row[2:],self.done)
            require(shape[0]==self.shape[0] and math.isclose(shape[1],self.shape[1],
                    rel_tol=1.e-7,abs_tol=1.e-5) and
                    max(abs(a-b) for a,b in zip(shape[2:],self.shape[2:]))<=1.e-4,
                    "重开保存点的特征数、体积或边界变化")
        self._seal(run)
        require(self.saved==self.points,"保存点未按计划完成，检查 read.log 和 checkpoints.json")
        if not self.prior:return rows
        # Only the verifier sees the joined history. The SDK log stays suffix-only.
        start=rows.index(reopened[0])+1
        return rows[:start]+self.prior["evidence"]+rows[start:]

    def failure(self,run):
        try:
            self._seal(run)
            log=run/"read.log"
            lines=log.read_text(ENCODING,errors="replace").splitlines() if log.is_file() else []
            last=next((r for r in reversed(lines) if r.startswith("building\t")),None)
            msg=f"最后尝试第 {int(last.split()[1])+1} 步。" if last else ""
            if self.saved:msg+=f"已保存至第 {self.saved[-1]} 步，修正后用 --from \"{run}\"。"
            elif self.prior:msg+="未生成新保存点，保留原作业。"
            return msg
        except (OSError,ValueError,RuntimeError,KeyError,IndexError,TypeError) as exc:
            return f"保存点未经确认。{exc}"

    def summary(self):
        return f"复用 {self.done} 步，本轮执行 {self.total-self.done} 步，新保存 {len(self.saved)} 个点。"

    def receipt(self):
        data=dict(reused_steps=self.done,executed_steps=self.total-self.done,
                  total_steps=self.total,checkpoints=self.saved)
        if self.prior:
            data.update(checkpoint_sha256=self.prior["sha256"],prefix_sha256=self.prior["prefix_sha256"])
        return dict(resume84=1,passed=True,input_sha256=self.input_hash,plan_sha256=self.plan_hash,
                    recovery=data)


def main(argv=None):
    import model_job
    p=argparse.ArgumentParser(prog="quick.py --resume",description=__doc__,allow_abbrev=False)
    p.add_argument("input",type=Path,help="与 --make 同格式的单件 JSON")
    p.add_argument("--from",dest="source",type=Path,help="带保存点的原作业目录")
    p.add_argument("--every",type=int,default=50,help="每 N 个建模步保存一次（默认 50，0 不新增保存点）")
    p.add_argument("--out",type=Path,help="新的作业目录")
    p.add_argument("--execute",action="store_true",help="启动隔离后台，默认仅预览")
    args=p.parse_args(argv)
    data=_read(args.input)[0]
    return model_job.build([data] if isinstance(data,dict) else data,args.out,args.execute,
                           checkpoint_every=args.every,resume_from=args.source)


if __name__=="__main__":
    try:
        sys.exit(main())
    except (ValueError,RuntimeError,OSError,KeyError,TypeError,AttributeError) as exc:
        sys.exit("未完成，请核对输入或作业记录。"+str(exc)[:350])
