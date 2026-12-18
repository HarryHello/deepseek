# 鲸鱼娘小窝的常用命令。
# CI 里跑的就是 `make lint && make test`——本地怎么样，线上就怎么样。

.PHONY: help test test-py mutate ci lint peak month today calendar facts sync-holidays check-holidays outfits doctor preview responsive moods gaze assets clean

help:            ## 看看有哪些命令
	@grep -E '^[a-z-]+:.*?##' $(MAKEFILE_LIST) | sed 's/:.*##/\t/' | column -t -s "$$(printf '\t')"

test:            ## 全部测试（Go / Rust / 浏览器不在的话会自动跳过）
	python3 -m unittest discover -s tests -v

test-py:         ## 只跑不需要外部工具链的那部分（go / rustc / 浏览器都不碰）
	python3 -m unittest tests.test_peak tests.test_whale tests.test_whale_cli \
	  tests.test_facts tests.test_ci_config tests.test_code_hygiene \
	  tests.test_readme_claims tests.test_home_outfits tests.test_mutate \
	  tests.test_asset_check tests.test_today tests.test_calendar

mutate:          ## 变异测试：故意改坏几处源码，看测试抓不抓得住（约 10 秒）
	python3 bin/mutate.py

ci:              ## 在干净 clone 里跑一遍 CI 的两条命令（只跑已提交的内容，约 1 分钟）
	@tmp=$$(mktemp -d) || exit 1; \
	trap 'rm -rf "$$tmp"' EXIT; \
	git clone -q . "$$tmp/repo" || exit 1; \
	$(MAKE) -C "$$tmp/repo" lint && $(MAKE) -C "$$tmp/repo" test

lint:            ## 源码检查：gofmt / go vet / rustfmt
	@cd bin/peakgo && files="$$(gofmt -l .)"; \
	  if [ -n "$$files" ]; then echo "gofmt 需要格式化：$$files"; exit 1; fi; \
	  echo "gofmt OK"
	cd bin/peakgo && go vet ./...
	@cd bin/peakgo && go build -o /dev/null . && echo "go build OK"
	rustfmt --check bin/peakrs/main.rs && echo "rustfmt OK"

peak:            ## 看一眼现在贵不贵
	python3 bin/peak.py

month:           ## 这个月的峰谷日历（make month MONTH=2027-02 看别的月）
	python3 bin/peak.py --month $(MONTH)

today:           ## 一屏看完今天：什么日子、贵不贵、还剩多少峰时、哪两小时划算
	python3 bin/today.py

calendar:        ## 编译 2027 月历 PDF（需要 typst；素材在 calendar/）
	cd calendar && python3 gen_data.py
	cd calendar && typst compile calendar.typ "2027-鲸鱼娘月历.pdf"

facts:           ## 看外部事实台账：谁该复核了
	python3 bin/facts.py

doctor:          ## 一键体检（本地、不联网、不需要 go/rust）：峰谷 + 台账 + 节假日同步 + 快速测试 + 对照图过期提示
	python3 bin/peak.py
	python3 bin/facts.py --strict
	python3 bin/sync_holidays.py --check
	$(MAKE) test-py
	@echo ""
	@echo "体检通过喵：本地这几样都正常。"
	@python3 bin/asset_check.py

sync-holidays:   ## 改完 data/cn-holidays.txt 之后，刷掉 index.html 里的内嵌副本
	python3 bin/sync_holidays.py

check-holidays:  ## 只检查内嵌副本同步没有（不同步就退出 1）
	python3 bin/sync_holidays.py --check

outfits:         ## 重画换装对照图 assets/outfits.webp（需要无头 Chrome + Pillow）
	python3 bin/outfits_sheet.py

preview:         ## 重拍主页预览图 assets/preview.webp（需要无头 Chrome + Pillow 转 WebP）
	python3 bin/shot.py

responsive:      ## 重拍手机竖屏 / 横屏对照图 assets/responsive.webp（需要无头 Chrome + Pillow 转 WebP）
	python3 bin/responsive_sheet.py

moods:           ## 重拍六种表情对照图 assets/moods.webp（需要无头 Chrome + Pillow）
	python3 bin/moods_sheet.py

gaze:            ## 重拍视线跟随对照图 assets/gaze.webp（需要无头 Chrome + Pillow）
	python3 bin/gaze_sheet.py

assets:          ## 一键重拍所有对照图（换装、表情、视线、预览、排版；需要无头 Chrome）
	$(MAKE) outfits
	$(MAKE) moods
	$(MAKE) gaze
	$(MAKE) preview
	$(MAKE) responsive
	python3 bin/asset_check.py --write

clean:           ## 清掉 __pycache__ 和编译出来的二进制
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
	rm -f bin/peakgo/peakgo
