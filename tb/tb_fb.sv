// Testbench for fb_top. Reads test vectors written by model/verify.py, runs
// one round per test and logs every dispatch, every pulse trigger and the
// deadline monitor's verdict. model/verify.py compares the log with the
// Python reference model cycle by cycle.
//
// With PROGRAMMABLE = 0 the order is the FIXED_ORDER parameter and the
// order written to the table is ignored; the vectors must use that order,
// give the limits in slot order, and expect slot numbers as ancilla tags.
//
// Vector file (whitespace-separated integers):
//   T
//   then per test: order[0..N_ANC-1] results[0..N_ANC-1] limit[0..N_ANC-1]
// Log lines:
//   D <test> <cycle> <unit> <ancilla>    dispatch
//   T <test> <cycle> <unit> <ancilla>    pulse trigger
//   M <test> <miss> <miss_id>            monitor verdict
module tb_fb #(
    parameter int N_ANC   = 8,
    parameter int N_UNITS = 1,
    parameter int F1      = 4,
    parameter int F0      = 1,
    parameter int T_W     = 10,
    parameter int PROGRAMMABLE = 1,
    parameter int ID_W    = (N_ANC > 1) ? $clog2(N_ANC) : 1,
    parameter logic [N_ANC*ID_W-1:0] FIXED_ORDER = '0
);

    logic clk = 1'b0;
    logic rst_n = 1'b0;
    always #5 clk = ~clk;

    logic                    ord_we = 1'b0, lim_we = 1'b0, start = 1'b0;
    logic [ID_W-1:0]         ord_addr = '0, ord_data = '0, lim_addr = '0;
    logic [T_W-1:0]          lim_data = '0;
    logic [N_ANC-1:0]        results = '0;
    logic                    active, round_done, miss;
    logic [N_UNITS-1:0]      trig;
    logic [N_UNITS*ID_W-1:0] trig_id;
    logic [ID_W-1:0]         miss_id;

`ifdef GATE
    // post-synthesis netlist: parameters are already applied
    fb_top dut (
`else
    fb_top #(.N_ANC(N_ANC), .N_UNITS(N_UNITS), .F1(F1), .F0(F0), .PROGRAMMABLE(PROGRAMMABLE),
             .T_W(T_W), .FIXED_ORDER(FIXED_ORDER)) dut (
`endif
        .clk(clk), .rst_n(rst_n),
        .ord_we(ord_we), .ord_addr(ord_addr), .ord_data(ord_data),
        .lim_we(lim_we), .lim_addr(lim_addr), .lim_data(lim_data),
        .start(start), .results(results), .active(active), .round_done(round_done),
        .trig(trig), .trig_id(trig_id), .miss(miss), .miss_id(miss_id)
    );

    int order_v [N_ANC];
    int res_v   [N_ANC];
    int lim_v   [N_ANC];
    int fd, fo, n_tests, cyc, r;
    string vec_file, log_file;
    int seen [N_ANC];
    logic [N_ANC-1:0] res_tmp;

    initial begin
        if (!$value$plusargs("vec=%s", vec_file)) $fatal(1, "missing +vec=");
        if (!$value$plusargs("log=%s", log_file)) $fatal(1, "missing +log=");
        fd = $fopen(vec_file, "r");
        fo = $fopen(log_file, "w");
        if (fd == 0 || fo == 0) $fatal(1, "cannot open vector or log file");
        r = $fscanf(fd, "%d", n_tests);

        repeat (3) @(negedge clk);
        rst_n = 1'b1;
        @(negedge clk);

        for (int t = 0; t < n_tests; t++) begin
            for (int k = 0; k < N_ANC; k++) r = $fscanf(fd, "%d", order_v[k]);
            for (int k = 0; k < N_ANC; k++) r = $fscanf(fd, "%d", res_v[k]);
            for (int k = 0; k < N_ANC; k++) r = $fscanf(fd, "%d", lim_v[k]);

            // program the order table and the deadline limits
            for (int k = 0; k < N_ANC; k++) begin
                ord_we = 1'b1; ord_addr = ID_W'(k); ord_data = ID_W'(order_v[k]);
                lim_we = 1'b1; lim_addr = ID_W'(k); lim_data = T_W'(lim_v[k]);
                @(negedge clk);
            end
            ord_we = 1'b0; lim_we = 1'b0;

            // one round
            // build the vector first, then drive it in one assignment
            for (int k = 0; k < N_ANC; k++) res_tmp[k] = res_v[k][0];
            results = res_tmp;
            start = 1'b1;
            @(negedge clk);           // start captured; this is cycle 0
            start = 1'b0;
            for (int k = 0; k < N_ANC; k++) seen[k] = 0;
            cyc = 0;
            while (!round_done) begin
`ifndef GATE
                // the dispatch trace is internal, so a netlist run logs triggers only
                if (dut.disp_valid) begin
                    $fwrite(fo, "D %0d %0d %0d %0d\n", t, cyc, dut.disp_unit, dut.disp_id);
                    seen[dut.disp_id]++;
                end
`endif
                for (int u = 0; u < N_UNITS; u++)
                    if (trig[u]) $fwrite(fo, "T %0d %0d %0d %0d\n", t, cyc, u, trig_id[u*ID_W +: ID_W]);
                cyc++;
                if (cyc > 4 * N_ANC * (F1 + F0) + 16) $fatal(1, "test %0d: round did not finish", t);
                @(negedge clk);
            end
`ifndef GATE
            for (int k = 0; k < N_ANC; k++)
                if (seen[k] != 1) $fatal(1, "test %0d: ancilla %0d dispatched %0d times", t, k, seen[k]);
`endif
            $fwrite(fo, "M %0d %0d %0d\n", t, miss, miss_id);
            @(negedge clk);
            if (active) $fatal(1, "test %0d: engine still active after round_done", t);
        end
        $fclose(fo);
        $display("tb_fb: %0d tests done (N_ANC=%0d N_UNITS=%0d)", n_tests, N_ANC, N_UNITS);
        $finish;
    end
endmodule
