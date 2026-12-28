namespace Tropo.Terminal;

// Слова интерфейса и частотная лексика английских оригиналов gettext.
static class EnglishWords
{
    public const string Data = @"
        a abbreviated abort aborted aborting about above absolute accept accepted access accessibility according
        account accounting accounts achievements act action actions activate activation active activity actual
        actually adapter add added adding addition additional address addresses adjust adjusting adjustment admin
        advanced affinity after again against aggregate airplane alarm albums algorithm aliases aliasing align aligned
        alignment all alloc allocate allocated allocating allow allowed aloud already also alternate always ambient
        ambiguous amend amount an analysis and animation animations annotate anonymous another anti antialiasing
        antivirus any anything anyway aperture app appear appearance appears append applications applied apply
        applying apps arcade archive archived are area arg args arithmetic armor arrange array arrays artists as
        ascending ask aspect assertion assign assignment assist associated assuming at attach attachment attachments
        attempt attempted attempting attribute attributes audio authenticate authentication author authorization auto
        autofill autofit automatic automatically autoplay autosave autosum avail available avatar average avoid away
        axis back background backing backslash backup backups backward badge badges balance bar based basic batch
        battery be because become been before beginning being belongs below benchmark between beyond bibliography big
        bin binary bind binding bindings bio black blank blanks blocked blocking blocks blocksize bluetooth blur body
        bold booklet bookmark bookmarklet bookmarks boot borderless borders both bots bottom boundary bounds box
        bracket break breaks brightness bring broadband broken browse browser browsing brush brushes bucket buffering
        bugs build building built builtin bullets bundles busy but by cache cached calculate calculation calculator
        calendar calibri call callback called calling calls camera campaign can cancel canceled cancelled cannot
        canonical canonicalize canvas capabilities capability capacity caps captions capture card cards cart cartridge
        cartridges case catalog categories category cell cells center certificate certificates chain challenge
        challenges change changed changes changing channel channels chapter chapters char character characters
        charging charmap chars charset chart charts chat chatbots chats chdir check checked checking checklist
        checklists checks checksum checksums child children choose chrome chunk cinematic cipher citation class
        classes classic clean cleaning cleanup clear cleared clearing client clipboard clock clone cloned cloning
        close closed closing cloud cmd co codec codecs collapse collate collated collating collation collection
        collections color colorize colors colour colours column columns combination combined comma command commands
        comment comments committed community compact compare comparing comparison compatibility compiled completed
        component compose compress compressed compressing compute computer conditional conf config configure
        configured confirm conflicting conflicts connect connection consider console consolidate constraint construct
        contact contacts contain container containing contains content contents context contiguous continue continued
        continuing contrast control controller controlling controls conversation conversations convert converted
        converting cookies cooperative copied copies copy copying correct correctly corrupt corrupted could couldn
        count counted counter counters counts cover create created creating creator credential credentials credits
        critical crop cross cruft crypt crypto csv curators currency current currently cursor curve custom
        customization customize cut cutscene cutscenes cylinder cylinders daemon dangling dark dashboard data database
        date day daylight days deals debugging decimal decimals decode decoding deconfigure decrease decrypt
        decryption deeply default defaults defender defined definitions deflate deinterlace delay delete deleted
        deleting deletion delimiter demo demos denied dependency deprecated depth dereference descending describe
        description descriptors deselect design designated desktop detach detached detailed details detect detected
        determine determining dev developer device devices diagnostic diagnostics dial dialogue dictate dictation did
        died differ differs difficulty digest digits dir direction directions directly directories directory dirs
        dirty disable disabled disabling disallow disassemble disc discarded discounts discovery discussions disk
        disklabel display displays distort distribute do document documentation documents does doesn domain don done
        double down download downloading downloads draft drafts draw drift drive drives drop dropdown dry dump dumped
        dup duplex duplicate duplicated duplicates during dynamic each easy echo eco economy edge edit editing edition
        editor effect effective effects either eject ellipse ellipsis email embedded emit emoji emojis emoticon
        emoticons empty enable enabled encoded encoding encountered encrypt encrypted encryption enctype end ended
        ending endpoint ends engine engines enhancements enough enter entered entering entire entries entry envelope
        envelopes environment eof epoch equal equalizer equation equations equipment erase eraser error errors
        ethernet evaluate even event events every everything everywhere exactly exceeded exceeds excel except
        exceptions exchange exclude exclusions exclusive exec execute executed executing exhausted exist existing
        exists exit exited exiting expand expect expected expecting expects experience expired expires explain
        explicitly explore explorer export exported exposure extend extended extensions external extra extract
        extracting eye failed failure fallback false family fast faster fault favorite favorites favourites feature
        featured features feedback fetch fetched fetching few field fields file filename filenames files filesystem
        filesystems fill filter filters financial find finding fingerprint finish finished finishing fired firefox
        firewall first fit fix fixed flag flags flip flush focus folder folders follow followed following font fonts
        footer footers footnote footnotes for forbidden force forced forcing forecast forget fork format formatted
        formatting formula formulas forward found fourth fps fraction frame frames free freeze frequency friends from
        front full fullscreen fully function functions future gain gallery game gamepad gameplay games gaming gamma
        garbage general generate generated generating generic genres geometry get getting gifs gift gifts give given
        giving glob glossy go good goto gradient grammar graph graphics grayscale greater grid gridlines group groups
        grow guest guides handle handled handler handouts handwriting happen hard has hash have hdr head header
        headers heading headings headphones heads health height hello help here hex hidden hide high highlight hint
        hints histogram history hole holes home horizontal host hostname hotkeys hotspot hour how html hub hud human
        hunks hyperlinks hyphenation icons identified identifier identity idle ignore ignored ignoring illegal image
        images immediately immersive implement implemented implies import important imported improper in inactive
        inappropriate inbox include including incognito incomplete inconsistent increase indent indentation index
        indicate indicates indie info information inhibit init initial initialization initialize initialized
        initializing ink input inputfile ins insecure insert inserts inside inspect install installed installing
        instead insufficient integer integrity intensity interactive interactively interface internet interrupt
        interrupted into intro invalid inventory invert invite invoke is isn issue issuer it italic item items its
        itself jobs join journal jpg jump junk just justify keep kernel key keybindings keyblock keyboard keycode
        keyfile keymap keyring keys keyserver keyslot keyslots keytab keyword kill killed known kvno label labels
        lacks landscape language languages large larger last lastlog later latest launch layer layers layout
        leaderboard leaderboards leading leap learn least leaving left length lens less letter level levels libraries
        library license life lifetime light lighting like limit limits line lines link links list listed listing
        listings lists live load loaded loading lobby local locally locate location locations lock locked locking log
        logged logging logical login logins logs long longer look looking lookup loop loose louder low lower lowercase
        macros made magic magnifier mail mailbox mailings main maintenance make makes making malformed malware manage
        manager mandatory manually many map mapping margins mark marked market marks mask master match matched matches
        matching matchmaking math matte max maximize maximum me meaningful meaningless mechanism media median medium
        meeting member members memory menu menus merchandise merge merged merging message messages metadata method
        microphone microsoft middle might migrated min minimal minimize minimum minute mismatch missing missions mixer
        mobile mode modified modifiers modify modifying monitor monitoring monochrome month months more most mount
        mounted mountpoint mounts mouse move moved moving msg multi multilevel multiplayer multiple multiplexed
        multiplier multitasking music must mute muted mutually my name named names namespace namespaces narrator
        navigate navigation near nearby necessary need needed needs negotiate neither nested network never new newer
        newline news next night nonce none nonexistent nonzero nor normal not notation notepad notes nothing
        notification notifications notify now nozzle number numbering numbers numeric numerical object objects
        occlusion occurred octal odd of off offers office offline old older omit on one online only ons onto op
        opacity opaque open opened opening operands operate operation optimization optimize optional options or order
        orientation origin original other others our out outdent outline outlook output outside overlapping overlaps
        override overrides overview overwrite overwriting overwritten owned owner ownership ownertrust pack package
        packaged packages packed packet packfile packs padding page pages paid paint painter pair pairs palette pane
        panel panes paper paragraph parameters parity parse parsed parser parsing part partial particles partition
        parts pass passed passphrase passwd password passwords past paste path pathname paths pathspec pattern
        patterns pause paused payments pc pdf peer pen pencil pending people percent percentage percentages perform
        performance period permission permissions permitted persistent personal personality personalization phone
        photo photos physical picture pictures pids pin pinned pipe pivot pivotchart pivottable pixels places plain
        platforms play playback player playlist please plural png podcast podcasts pointer points policy polls polygon
        popular portable portrait positions positive possibilities possible possibly poster power powerpoint preceding
        predicate preference preferences preferred premature prepare present presentation presenter preserve press
        pretty preview previous previously prices primary principal print printer printers printing priority privacy
        private privilege privileges probably probe probing problem proceed process processed processes processing
        product profile profiles profiling program programs progress projection prompt proofing propagation properly
        properties protect protected protection protocol provide provided proxy prune public purging put qualified
        quality quarantine quarantined query quest quests queue queues quick quiet quieter quit quote quoted quoting
        radio random range ranges ransomware rate rather rating ratings ratio raw reachable reached reactions read
        readable reader reading reads ready really realm reason rebasing reboot recalculate receive received receiving
        recent recipient recognize recognized recommendations recommended reconnect record recorded recorder recording
        records recovery rectangle recurse recursive recursively recycle redeem redirect redo reduction reencryption
        ref referenced references refers refname refresh refs refusing regexp region registered regular rejected
        related relative release releases reload remaining reminders removal remove removed removing rename renamed
        renaming rendering reopen repack repair repeat repeated replace replaced replacement replay reply repo report
        reported reports request requested requests require required requirements requires reserved reset resize
        resizing resolution resolve resolved resolving resource resources responder response restart restore restoring
        restrict restricted result resulted resulting results resume resync retrieve retrieving retry return returned
        reuse rev reverse revert review reviews revoke revoked revoker rewards rewind rewrite ribbon right roaming
        room root rotate route row rows rule ruler rulers rules run running runtime sam same saturation save saved
        saver saves saving scalar scale scan scanners scanning scans scenarios schedule scheduled scheduling scheme
        scientific scope score scores screen screens screenshot screenshots search searching second seconds secret
        secs section sectors secure security see seek seems select selected selection self sellers semaphore send
        sending sensitive sensitivity sent sentence separated separator sequence serial server servers service
        services session sessions set sets setting settings setup sfx shading shadows shallow shape shapes share
        shared sharing sharp sharpness sheet sheets shell shells shop short shortcut shortcuts shot should show shows
        shrink shuffle shutdown shutter sidebar sided sign signal signals signature signed signing silent simple
        simplex since single singleplayer site sites size sizes skills skip skipped skipping slave sleep slicer
        slicers slide slides slideshow slower small smaller smartart snap snapshot socket solo solver some songs sorry
        sort sortby sorted sorting sound sounds soundtracks source space spaces spacing spam sparklines sparse spatial
        spawn speaker speakers spec special specials specific specification specified specify specifying speech speed
        spelling split spreadsheet staged stamp standard staple stapling starred start started starting startup stat
        state statement static statistics stats status stdin stdout step stickers still stop stopped storage store
        stored stories storing story straighten strange strategy stray stream streams strict strikethrough string
        strings strip stroke structure style styles subject subkey subkeys submodule submodules subordinate subprocess
        subscript subsystem subtitle subtitles subtotal subtree succeeded success successful successfully such suffix
        suitable sum summary superscript supplementary supplied support supported supports suppress sure survival
        suspend svc swap switch switching symbol symbolic symbols symlink symlinks symmetric sync synchronization
        synchronized syntax system systems tab table tables tabs tagged tags take takes tamper tape targets task
        taskbar tasks teams tell temp template templates temporary terminate terminated terminating test text
        textdomain texture textures tgt than that the their theme themes then there thesaurus these they thickness
        third this threat threats three through thumbnails ticket tiles time timed timeline timelines timeout timer
        times timestamp timestamps timezone timing tips title titles to today together toggle token tomorrow toner too
        tool toolbar toolbars tools top total touch touchpad track tracked tracking tracks traditional trailer
        trailers trailing transform transitions translate translated translation transparency transparent transport
        trash tray trays treat treated tree trees trending trim troubleshoot troubleshooters troubleshooting true
        truncate truncated truncating trust trusted try trying tty turn tutorial tutorials twice two type typescript
        typing uid unable unavailable unbalanced unbound unchanged uncollated uncompressed undefined underline undo
        unexpected unexpectedly unfreeze ungroup unhandled uninitialized uninstall unit units unknown unless unlink
        unlock unmatched unmerged unmount unmounted unmute unpack unparsing unpin unreachable unread unrecognised
        unrecognized unsafe unset unshare unspecified unsupported unterminated until untracked unusable unused unzip
        up upcoming update updated updates updating upgrade upload uploads upper uppercase uptime us usable usage usb
        use used useful user username users uses using validation validity value values verbose verified verify
        verifying version vertical vibration video videos view viewer violation virus visible visualization
        visualizations voice voices volume vpn vsync vulnerabilities wait waiting walkthrough wallpaper want wanted
        warning warnings was watch watermark way weak weapons web website websites week weekday welcome well were what
        when where whether which while white whitespace whole whose why wide width wifi will window windowed windows
        wipe wired wireless wish wishlist with within without word wordart words work workbook worker working
        worksheet workshop workspace workspaces worktree world would wrap writable write writing written wrong xbox
        xml year yes yesterday yet you your zip zoom";
}
