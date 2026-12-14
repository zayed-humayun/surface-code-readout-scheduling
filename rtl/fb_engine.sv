// Conditional-reset feedback engine.
//
// `start` latches the results of all N_ANC ancillas, which a simultaneous
// multiplexed readout delivers together. From the next cycle the dispatcher
// takes the ancillas in the order given by the order table, one per cycle,
// and hands each to the lowest-numbered free unit. A unit stays busy F1
// cycles for a result of 1 (decide, then trigger the X pulse) and F0 cycles
// for a result of 0 (decide only).
//
// The order is the scheduling knob. Two implementations:
//   PROGRAMMABLE != 0  The order table is a register file written through the
//                      ord_* port. Each dispatch reads order_tab[ptr] and then
//                      res_q[order_tab[ptr]]: two N_ANC-to-1 multiplexers.
//   PROGRAMMABLE == 0  The order is fixed at synthesis time by FIXED_ORDER
//                      (entry k, bits k*ID_W +: ID_W, is the ancilla sent k-th;
//                      all zeros means index order). `start` stores the results
//                      already permuted into dispatch order, which is only
//                      wiring, and each dispatch shifts the next bit out.
//                      Ancillas are tagged by dispatch slot: disp_id and
//                      trig_id carry k, not FIXED_ORDER[k]. Mapping slot k back
//                      to its qubit is again only wiring, at the pulse outputs,
//                      so every fixed order costs the same logic as index order.
//
// Tags are what the deadline monitor indexes its limit table with, so in a
// fixed-order build the limits are written in slot order.
module fb_engine #(
    parameter int N_ANC        = 8,
    parameter int N_UNITS      = 1,
    parameter int F1           = 4,
    parameter int F0           = 1,
    parameter int PROGRAMMABLE = 1,
    parameter int ID_W         = (N_ANC > 1) ? $clog2(N_ANC) : 1,
    parameter logic [N_ANC*ID_W-1:0] FIXED_ORDER = '0
) (
    input  logic                     clk,
    input  logic                     rst_n,
    // order-table write port (used when PROGRAMMABLE = 1)
    /* verilator lint_off UNUSEDSIGNAL */
    input  logic                     ord_we,
    input  logic [ID_W-1:0]          ord_addr,
    input  logic [ID_W-1:0]          ord_data,
    /* verilator lint_on UNUSEDSIGNAL */
    // one round of results
    input  logic                     start,
    input  logic [N_ANC-1:0]         results,
    output logic                     active,
    output logic                     round_done,
    // per-unit outputs
    output logic [N_UNITS-1:0]       trig,
    output logic [N_UNITS*ID_W-1:0]  trig_id,
    // dispatch trace, for verification
    output logic                     disp_valid,
    output logic [ID_W-1:0]          disp_id,
    output logic [(N_UNITS > 1 ? $clog2(N_UNITS) : 1)-1:0] disp_unit
);
    localparam int FMAX  = (F1 > F0) ? F1 : F0;
    localparam int CNT_W = $clog2(FMAX + 1);
    localparam int PTR_W = $clog2(N_ANC + 1);
    localparam int U_W   = (N_UNITS > 1) ? $clog2(N_UNITS) : 1;

    logic [N_ANC-1:0] res_q;
    logic [ID_W-1:0]  next_id;
    logic [PTR_W-1:0] ptr;

    // ---- order table and result path ------------------------------------
    logic [N_ANC-1:0] res_in;    // what `start` stores in res_q
    logic [N_ANC-1:0] res_nxt;   // res_q after a dispatch
    logic             next_bit;

    generate
        if (PROGRAMMABLE != 0) begin : g_prog
            logic [ID_W-1:0] order_tab [0:N_ANC-1];
            always_ff @(posedge clk) begin
                if (ord_we) order_tab[ord_addr] <= ord_data;
            end
            assign res_in   = results;
            assign res_nxt  = res_q;
            assign next_bit = res_q[next_id];
            assign next_id  = order_tab[ptr[ID_W-1:0]];
        end else begin : g_fixed
            for (genvar k = 0; k < N_ANC; k++) begin : g_perm
                // ancilla sent k-th; all-zero FIXED_ORDER means index order
                localparam int SRC = (FIXED_ORDER == '0) ? k : {{(32-ID_W){1'b0}}, FIXED_ORDER[k*ID_W +: ID_W]};
                assign res_in[k] = results[SRC];
            end
            assign res_nxt  = res_q >> 1;
            assign next_bit = res_q[0];
            assign next_id  = ptr[ID_W-1:0];   // slot tag
        end
    endgenerate

    // ---- units -----------------------------------------------------------
    logic [N_UNITS-1:0] free, done, load;

    logic             want;
    logic [CNT_W-1:0] next_cnt;

    assign want     = active && (ptr < PTR_W'(N_ANC));
    assign next_cnt = next_bit ? CNT_W'(F1) : CNT_W'(F0);

    // lowest-numbered free unit takes the ancilla
    always_comb begin
        load      = '0;
        disp_unit = '0;
        for (int u = N_UNITS - 1; u >= 0; u--) begin
            if (free[u]) disp_unit = U_W'(u);
        end
        if (want && (free != '0)) load[disp_unit] = 1'b1;
    end

    assign disp_valid = (load != '0);
    assign disp_id    = next_id;

    generate
        for (genvar u = 0; u < N_UNITS; u++) begin : g_unit
            fb_unit #(.ID_W(ID_W), .CNT_W(CNT_W)) unit (
                .clk(clk), .rst_n(rst_n),
                .load(load[u]), .load_id(next_id), .load_bit(next_bit), .load_cnt(next_cnt),
                .free(free[u]), .done(done[u]), .trig(trig[u]), .id(trig_id[u*ID_W +: ID_W])
            );
        end
    endgenerate

    // ---- round control ---------------------------------------------------
    logic all_idle;
    assign all_idle   = (free == '1) && (done == '0);
    assign round_done = active && (ptr == PTR_W'(N_ANC)) && all_idle;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            active <= 1'b0;
            ptr    <= '0;
            res_q  <= '0;
        end else if (start) begin
            active <= 1'b1;
            ptr    <= '0;
            res_q  <= res_in;
        end else begin
            if (disp_valid) begin
                ptr   <= ptr + PTR_W'(1);
                res_q <= res_nxt;
            end
            if (round_done) active <= 1'b0;
        end
    end

`ifndef SYNTHESIS
    // A new round must not start while units are still busy.
    always @(posedge clk) begin
        if (start && !all_idle)
            $error("fb_engine: start while units are busy");
    end
`endif
endmodule
