"""CSRNG behavioral testbench: instantiate, generate, reseed, uninstantiate zeroization."""
import json
import pathlib
import sys

out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
out.mkdir(parents=True, exist_ok=True)
cfg = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
label = cfg.get("label", "")
k = cfg.get("knobs") or {}
sw = int(k.get("seedWords", 4))
fips = bool(k.get("fipsMode", True))

(out / f"Csrng{label}Tb.bsv").write_text(f'''package Csrng{label}Tb;

import ConfigReg::*;
import RegIf::*;
import Csrng::*;

(* synthesize *)
module mkCsrng{label}Tb(Empty);
  CsrngIfc#(8, 32, {sw}) dut <- mkCsrng(CsrngCfg {{ fipsMode: {str(fips).title()} }});
  Reg#(Bit#(8)) step <- mkConfigReg(0);
  Reg#(Bool) bad <- mkConfigReg(False);
  Reg#(Bool) irqObs <- mkConfigReg(False);
  Reg#(Bit#(32)) g0 <- mkConfigReg(0);
  Reg#(Bit#(16)) wdCyc <- mkConfigReg(0);

  rule watchdog;
    wdCyc <= wdCyc + 1;
    if (wdCyc > 500) begin $display("FAIL TIMEOUT CsrngTb"); $finish(1); end
  endrule

  rule obs_irq;
    irqObs <= dut.irq;
  endrule

  rule run;
    Bool failNow = False;
    case (step)
      0: noAction;
      1: begin
        let _ <- dut.regs.access(RegReq {{ addr: 8'h00, write: True, wdata: 32'h3, wstrb: 4'hF }});
      end
      2: begin
        // Generate before instantiate -> err_uninst
        let _ <- dut.regs.access(RegReq {{ addr: 8'h08, write: True, wdata: 32'h3, wstrb: 4'hF }});
      end
      5: begin
        let st <- dut.regs.access(RegReq {{ addr: 8'h10, write: False, wdata: 0, wstrb: 4'hF }});
        if (st.rdata[2] != 1'b1) begin $display("FAIL expected uninst err st=%08h", st.rdata); failNow = True; end
      end
      6: begin
        let _ <- dut.regs.access(RegReq {{ addr: 8'h04, write: True, wdata: 32'h1357_2468, wstrb: 4'hF }});
      end
      7: begin
        let _ <- dut.regs.access(RegReq {{ addr: 8'h08, write: True, wdata: 32'h1, wstrb: 4'hF }}); // instantiate
      end
      10: begin
        let _ <- dut.regs.access(RegReq {{ addr: 8'h08, write: True, wdata: 32'h3, wstrb: 4'hF }}); // generate 1
      end
      13: begin
        let gb <- dut.regs.access(RegReq {{ addr: 8'h0C, write: False, wdata: 0, wstrb: 4'hF }});
        if (!irqObs || gb.rdata == 0) begin $display("FAIL gen0=%08h irq=%b", gb.rdata, irqObs); failNow = True; end
        g0 <= gb.rdata;
      end
      14: begin
        let _ <- dut.regs.access(RegReq {{ addr: 8'h08, write: True, wdata: 32'h3, wstrb: 4'hF }}); // generate 2
      end
      17: begin
        let gb <- dut.regs.access(RegReq {{ addr: 8'h0C, write: False, wdata: 0, wstrb: 4'hF }});
        let st <- dut.regs.access(RegReq {{ addr: 8'h10, write: False, wdata: 0, wstrb: 4'hF }});
        if (gb.rdata == g0 || st.rdata[3] != 1'b1) begin $display("FAIL gen1=%08h g0=%08h", gb.rdata, g0); failNow = True; end
      end
      18: begin
        let _ <- dut.regs.access(RegReq {{ addr: 8'h08, write: True, wdata: 32'h5, wstrb: 4'hF }}); // uninstantiate
      end
      21: begin
        let st <- dut.regs.access(RegReq {{ addr: 8'h10, write: False, wdata: 0, wstrb: 4'hF }});
        let gb <- dut.regs.access(RegReq {{ addr: 8'h0C, write: False, wdata: 0, wstrb: 4'hF }});
        if (st.rdata[3] != 1'b0 || gb.rdata != 0) begin $display("FAIL uninst st=%08h gb=%08h", st.rdata, gb.rdata); failNow = True; end
      end
      default: if (step >= 23) begin
        if (bad || failNow) $finish(1);
        else begin $display("PASS CsrngTb"); $finish(0); end
      end
    endcase
    if (failNow) bad <= True;
    step <= step + 1;
  endrule
endmodule

endpackage
''', encoding="utf-8", newline="\n")
